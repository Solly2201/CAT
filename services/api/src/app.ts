import express from "express";
import cors from "cors";
import helmet from "helmet";
import rateLimit from "express-rate-limit";
import { pinoHttp } from "pino-http";
import mongoose from "mongoose";
import { ZodError } from "zod";
import { randomUUID } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";
import { env } from "./config/env.js";
import { logger, requestLoggingOptions } from "./lib/logger.js";
import { authRouter } from "./routes/auth.js";
import { civicRouter } from "./routes/civic.js";
import { corpusRouter } from "./routes/corpus.js";
import { legalRouter } from "./routes/legal.js";
import { petitionRouter } from "./routes/petitions.js";

// Mongoose connection states: 1 is connected, 2 is connecting.
const mongoIsReady = () => mongoose.connection.readyState === 1;

// "up" when the AI service answers /health and reports no degraded state,
// "degraded" when it answers but runs on a fallback, "down" otherwise.
// Bounded at 2 s so a hung dependency cannot stall the probe itself.
const probeAiService = async (): Promise<"up" | "degraded" | "down"> => {
  try {
    const result = await fetch(`${env.AI_SERVICE_URL}/health`, { signal: AbortSignal.timeout(2000) });
    if (!result.ok) return "down";
    const body = (await result.json().catch(() => ({}))) as { status?: string };
    return body.status === "ok" ? "up" : "degraded";
  } catch {
    return "down";
  }
};

export const createApp = () => {
  const app = express();
  app.disable("x-powered-by");
  if (env.TRUST_PROXY_HOPS > 0) app.set("trust proxy", env.TRUST_PROXY_HOPS);
  app.use(helmet());
  app.use(cors({ origin: env.WEB_ORIGIN, credentials: false }));
  app.use(
    pinoHttp({
      logger,
      // Correlates every line of one request, including the error log.
      genReqId: (request: IncomingMessage) =>
        (request.headers["x-request-id"] as string) ?? randomUUID(),
      // Only the outcome is interesting at info level; a 4xx is the
      // client's problem and a 5xx is ours, so they are graded apart.
      customLogLevel: (_request: IncomingMessage, response: ServerResponse, error?: Error) => {
        if (error || response.statusCode >= 500) return "error";
        if (response.statusCode >= 400) return "warn";
        return "info";
      },
      ...requestLoggingOptions
    })
  );

  // After the logger, so a body that fails to parse is still logged with its
  // request id (and the error handler always has request.log).
  app.use(express.json({ limit: "1mb" }));

  // Health checks are registered BEFORE the rate limiter, deliberately.
  //
  // The limiter allows 100 requests per 15 minutes per IP. The container
  // healthcheck polls /health every 15 seconds from 127.0.0.1, which is
  // 60 requests per window from a single address -- 60% of the budget
  // before a single citizen has done anything. Once the window fills,
  // /health starts returning 429, Docker reads that as unhealthy and
  // restarts a container that was working perfectly. Behind a reverse
  // proxy the same collapse happens sooner, because without a trust
  // proxy setting every caller shares the proxy's address.
  //
  // Verified: with the limiter in front, /health returned 429 from the
  // 101st request onward.
  //
  // Neither endpoint reveals anything or costs anything -- liveness is a
  // constant and readiness reads an in-process connection flag -- so
  // exempting them removes a self-inflicted outage without opening an
  // abuse surface.

  // Liveness: the process is up. Kept dependency-free so a database
  // outage does not make the container look dead and get restarted.
  app.get("/health", (_request, response) => response.json({ status: "ok", service: "cap-api" }));

  // Readiness: whether this instance can actually serve traffic.
  // MongoDB gates readiness: without it no account, report or petition
  // request can succeed. The AI service is reported but does not gate it,
  // because civic and petition traffic is unaffected by an AI outage and
  // failing readiness would take those down too (a dependency cascade).
  app.get("/health/ready", async (_request, response) => {
    const ready = mongoIsReady();
    const ai = await probeAiService();
    return response.status(ready ? 200 : 503).json({
      status: ready ? (ai === "up" ? "ready" : "degraded") : "unavailable",
      service: "cap-api",
      dependencies: { mongodb: ready ? "up" : "down", ai }
    });
  });

  app.use(rateLimit({ windowMs: 15 * 60 * 1000, limit: 100, standardHeaders: "draft-8", legacyHeaders: false }));

  app.use("/api/auth", authRouter);
  app.use("/api/civic", civicRouter);
  app.use("/api/corpus", corpusRouter);
  app.use("/api/legal", legalRouter);
  app.use("/api/petitions", petitionRouter);

  app.use((error: unknown, request: express.Request, response: express.Response, _next: express.NextFunction) => {
    if (error instanceof ZodError) {
      return response.status(400).json({ message: "Invalid request data.", issues: error.flatten() });
    }
    // body-parser rejections carry their own client-error status: malformed
    // JSON is 400 and an oversized body 413. Anything else is our fault.
    const parserType = (error as { type?: unknown })?.type;
    if (parserType === "entity.parse.failed") {
      return response.status(400).json({ message: "The request body is not valid JSON." });
    }
    if (parserType === "entity.too.large") {
      return response.status(413).json({ message: "The request body is too large." });
    }
    // request.log carries the request id, so a 500 in the logs can be
    // traced back to the request that produced it.
    (request.log ?? logger).error(
      { err: error, route: request.originalUrl.split("?")[0], method: request.method },
      "Unhandled request error"
    );
    return response.status(500).json({ message: "An unexpected error occurred." });
  });

  return app;
};

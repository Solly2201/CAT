import { createServer } from "node:http";
import { once } from "node:events";
import { Writable } from "node:stream";
import { pinoHttp } from "pino-http";
import pino from "pino";
import { describe, expect, it } from "vitest";
import { logger, redactOptions, requestLoggingOptions } from "./logger.js";

/**
 * Redaction is a security control, so it is tested rather than assumed.
 *
 * The exported logger is silent under NODE_ENV=test, so these build a
 * probe from the same `redactOptions` the app uses and capture what it
 * serialises. Testing the shared options means the app cannot drift away
 * from what is asserted here.
 */
const probe = () => {
  const lines: string[] = [];
  const instance = pino(
    { level: "info", redact: redactOptions },
    { write: (line: string) => lines.push(line) } as never
  );
  return { instance, output: () => lines.join("") };
};

describe("logger redaction", () => {
  it("never writes a bearer token from a request header", () => {
    const { instance, output } = probe();

    instance.info(
      { req: { headers: { authorization: "Bearer super.secret.jwt", accept: "application/json" } } },
      "incoming"
    );

    expect(output()).not.toContain("super.secret.jwt");
    expect(output()).toContain("[redacted]");
    expect(output()).toContain("application/json");
  });

  it("never writes a raw password or its hash", () => {
    const { instance, output } = probe();

    instance.info(
      {
        body: { email: "citizen@example.com", password: "not-a-real-password-9f3a" },
        user: { passwordHash: "$2b$12$abcdefghijklmnop" }
      },
      "register"
    );

    expect(output()).not.toContain("not-a-real-password-9f3a");
    expect(output()).not.toContain("$2b$12$abcdefghijklmnop");
    expect(output()).toContain("citizen@example.com");
  });

  it("never writes a verification token or its hash", () => {
    const { instance, output } = probe();

    instance.info(
      { verification: { token: "raw-verification-token", tokenHash: "sha256-of-it" } },
      "verify"
    );

    expect(output()).not.toContain("raw-verification-token");
    expect(output()).not.toContain("sha256-of-it");
  });

  it("never writes a session cookie", () => {
    const { instance, output } = probe();

    instance.info({ req: { headers: { cookie: "session=do-not-log-me" } } }, "incoming");

    expect(output()).not.toContain("do-not-log-me");
  });

  it("stays silent in the test environment so suites are readable", () => {
    expect(logger.level).toBe("silent");
  });
});

it("keeps request query values and authorization out of structured and message logs", async () => {
  let logs = "";
  const destination = new Writable({
    write(data, _encoding, callback) {
      logs += data.toString();
      callback();
    }
  });
  const logging = pinoHttp({ logger: pino({ redact: redactOptions }, destination), ...requestLoggingOptions });
  const server = createServer((request, response) => {
    logging(request, response);
    response.end("ok");
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  try {
    const address = server.address();
    if (address === null || typeof address === "string") throw new Error("Expected TCP port");
    const response = await fetch(`http://127.0.0.1:${address.port}/health?sample=private-marker`, {
      headers: { authorization: "Bearer test-only-authorization-marker" }
    });
    await response.text();
    const logged = JSON.parse(logs.trim());
    expect(logged.req.path).toBe("/health");
    expect(logged.route).toBe("/health");
    expect(logged.msg).toBe("GET /health 200");
    expect(logs).not.toContain("private-marker");
    expect(logs).not.toContain("test-only-authorization-marker");
  } finally {
    server.close();
    await once(server, "close");
  }
});

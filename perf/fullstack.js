// Full-stack k6 workload for CAT. Run against an ISOLATED compose project
// (see perf/README.md), never against a deployment holding real data: it
// registers synthetic accounts and creates reports, petitions and signatures.
//
//   PROFILE=baseline|load|spike|stress|soak  (default load)
//   BASE=http://api:4000/api   (http://web/api to go through the web nginx)
//   LEGAL_ONLY=1 | NO_AI=1     (AI endpoints only | database endpoints only)
//
// The API must run with TRUST_PROXY_HOPS=1. Each request carries a
// synthetic X-Forwarded-For address, so the per-IP rate limits behave as
// they would for a population of citizens behind one reverse proxy.
// 429 responses are counted separately (rate_limited) and are not errors.
import http from "k6/http";
import { group, sleep } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";
import exec from "k6/execution";

const BASE = __ENV.BASE || "http://api:4000/api";
const PROFILE = __ENV.PROFILE || "load";
const USERS = Number(__ENV.USERS || 40);
const png = open("./fixture.png", "b");

const unexpected = new Rate("unexpected_errors");
const rateLimited = new Counter("rate_limited");
// 503 from the AI admission control: intentional load shedding, not a fault.
const busy = new Counter("busy_rejections");
const legalLatency = new Trend("legal_answer_ms", true);
const uploadLatency = new Trend("civic_upload_ms", true);
const signLatency = new Trend("petition_sign_ms", true);

const profiles = {
  baseline: [{ duration: "1m", target: 5 }],
  load: [
    { duration: "30s", target: 30 },
    { duration: "3m", target: 30 },
    { duration: "15s", target: 0 }
  ],
  spike: [
    { duration: "20s", target: 10 },
    { duration: "10s", target: 120 },
    { duration: "40s", target: 120 },
    { duration: "10s", target: 10 },
    { duration: "40s", target: 10 }
  ],
  stress: [
    { duration: "1m", target: 50 },
    { duration: "1m", target: 100 },
    { duration: "1m", target: 200 },
    { duration: "30s", target: 0 }
  ],
  soak: [
    { duration: "1m", target: 20 },
    { duration: "12m", target: 20 },
    { duration: "30s", target: 0 }
  ]
};

export const options = {
  setupTimeout: "5m",
  scenarios: {
    mixed: { executor: "ramping-vus", stages: profiles[PROFILE], gracefulRampDown: "10s" }
  },
  thresholds: {
    // Recorded, not tuned: the report states whatever these measure.
    unexpected_errors: ["rate<0.05"],
    // Declared only so k6 reports a latency breakdown per endpoint
    // (account setup is excluded by its own tag).
    ...Object.fromEntries(
      [
        "legal_answer",
        "corpus_search",
        "civic_create",
        "civic_mine",
        "civic_detail",
        "authority_queue",
        "authority_transition",
        "petition_list",
        "petition_detail",
        "petition_sign"
      ].map((name) => [`http_req_duration{name:${name}}`, ["max>=0"]])
    )
  },
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"]
};

const ip = () => {
  const v = exec.vu.idInTest;
  return `10.${(v >> 8) & 255}.${v & 255}.${(exec.vu.iterationInScenario % 250) + 1}`;
};

const headers = (token, extra = {}) => ({
  "X-Forwarded-For": ip(),
  ...(token ? { Authorization: `Bearer ${token}` } : {}),
  ...extra
});

const classify = (response, expected, sheddable = false) => {
  if (response.status === 429) {
    rateLimited.add(1);
    return;
  }
  if (sheddable && response.status === 503) {
    busy.add(1);
    return;
  }
  unexpected.add(!expected.includes(response.status));
};

const QUESTIONS = [
  "What is the punishment for theft?",
  "Can the police arrest without a warrant?",
  "How do I file an RTI application?",
  "What are my rights if I am arrested?",
  "What is anticipatory bail?",
  "Is a FIR required for a cognizable offence?",
  "What does the Consumer Protection Act say about defective goods?",
  "What is the fee for an RTI request?",
  "What is the right to equality under the Constitution?",
  "Can a landlord cut off water supply?",
  "what about if the goods were bought online",
  "What is cheating under the Bharatiya Nyaya Sanhita?"
];
// UNIQUE=1 varies the wording (12 x 20 x 8 = 1,920 texts, more than the
// 1,024-entry score cache), so the safety classifier actually runs instead
// of answering from its cache. Place names and closings only: digits could
// be read as a bare section number.
const CITIES = ["Pune", "Mumbai", "Delhi", "Nagpur", "Indore", "Bhopal", "Jaipur", "Lucknow", "Patna", "Ranchi",
  "Surat", "Nashik", "Thane", "Kochi", "Mysuru", "Guwahati", "Shimla", "Agra", "Varanasi", "Madurai"];
const CLOSINGS = ["", " Please explain.", " Thank you.", " I need to understand this.", " Kindly help.",
  " What should I know?", " Is that correct?", " I am a student."];
const pick = (list) => list[Math.floor(Math.random() * list.length)];
const question = () => {
  const q = pick(QUESTIONS);
  return __ENV.UNIQUE ? `I live in ${pick(CITIES)}. ${q}${pick(CLOSINGS)}` : q;
};

const SEARCHES = ["bail", "information officer", "consumer complaint", "arrest", "equality", "cheating"];

export function setup() {
  const tokens = [];
  for (let i = 0; i < USERS; i += 1) {
    const email = `perf-${PROFILE}-${Date.now()}-${i}@example.test`;
    const password = "Perf-test-password-1";
    const h = { "Content-Type": "application/json", "X-Forwarded-For": `10.250.${i >> 8}.${i & 255}` };
    const reg = http.post(
      `${BASE}/auth/register`,
      JSON.stringify({ fullName: `Perf User ${i}`, email, password, acceptedDisclaimer: true }),
      { headers: h, tags: { name: "setup" } }
    );
    const token = reg.json("verification.token");
    http.post(`${BASE}/auth/verify-email`, JSON.stringify({ token }), { headers: h, tags: { name: "setup" } });
    const login = http.post(`${BASE}/auth/login`, JSON.stringify({ email, password }), { headers: h, tags: { name: "setup" } });
    tokens.push(login.json("token"));
  }
  const auth = http.post(
    `${BASE}/auth/login`,
    JSON.stringify({ email: "authority@cap.local", password: "CAPAuthority!2026" }),
    { headers: { "Content-Type": "application/json", "X-Forwarded-For": "10.251.0.1" } }
  );
  // One shared petition that every user signs, to test signature integrity
  // under concurrency.
  const petition = http.post(
    `${BASE}/petitions`,
    JSON.stringify({
      category: "infrastructure",
      title: `Perf petition ${PROFILE} ${Date.now()}`,
      description:
        "Synthetic petition used only by the isolated performance test to exercise concurrent signing.",
      signatureGoal: 100
    }),
    { headers: headers(tokens[0], { "Content-Type": "application/json" }) }
  );
  return { tokens, authority: auth.json("token"), petitionId: petition.json("petition.id") };
}

export default function (data) {
  const token = data.tokens[(exec.vu.idInTest - 1) % data.tokens.length];
  // LEGAL_ONLY: AI endpoints only. NO_AI: database-backed actions only.
  const roll = __ENV.LEGAL_ONLY ? 0 : __ENV.NO_AI ? 0.55 + Math.random() * 0.45 : Math.random();

  if (roll < 0.4) {
    group("legal answer", () => {
      const q = question();
      const r = http.post(`${BASE}/legal/answer`, JSON.stringify({ question: q }), {
        headers: headers(null, { "Content-Type": "application/json" }),
        tags: { name: "legal_answer" }
      });
      legalLatency.add(r.timings.duration);
      classify(r, [200], true);
    });
  } else if (roll < 0.55) {
    group("corpus", () => {
      const q = SEARCHES[Math.floor(Math.random() * SEARCHES.length)];
      const r = http.get(`${BASE}/corpus/search?q=${encodeURIComponent(q)}&top_k=5`, {
        headers: headers(null),
        tags: { name: "corpus_search" }
      });
      classify(r, [200], true);
    });
  } else if (roll < 0.65) {
    group("civic create with photo", () => {
      const lat = 19.0 + Math.random() * 0.2;
      const lon = 72.8 + Math.random() * 0.2;
      const r = http.post(
        `${BASE}/civic/reports`,
        {
          category: "garbage",
          title: `Perf report ${exec.vu.idInTest}-${exec.vu.iterationInScenario}`,
          description: "Synthetic report created by the isolated performance test run.",
          latitude: String(lat),
          longitude: String(lon),
          acknowledgeDuplicates: "true",
          image: http.file(png, "photo.png", "image/png")
        },
        { headers: headers(token), tags: { name: "civic_create" } }
      );
      uploadLatency.add(r.timings.duration);
      classify(r, [201, 409]);
    });
  } else if (roll < 0.8) {
    group("civic read", () => {
      const r = http.get(`${BASE}/civic/reports/mine?limit=10`, { headers: headers(token), tags: { name: "civic_mine" } });
      classify(r, [200]);
      const first = r.status === 200 ? r.json("reports.0.id") : null;
      if (first) {
        classify(http.get(`${BASE}/civic/reports/${first}`, { headers: headers(token), tags: { name: "civic_detail" } }), [200]);
      }
    });
  } else if (roll < 0.87) {
    group("authority queue and transition", () => {
      const q = http.get(`${BASE}/civic/authority/reports?status=SUBMITTED&limit=5`, {
        headers: headers(data.authority),
        tags: { name: "authority_queue" }
      });
      classify(q, [200]);
      const id = q.status === 200 ? q.json("reports.0.id") : null;
      if (id) {
        // Concurrent authorities race for the same report. The loser gets 409
        // (version conflict) or 422 (it is already UNDER_REVIEW); one wins.
        const t = http.post(`${BASE}/civic/reports/${id}/transitions`, JSON.stringify({ status: "UNDER_REVIEW" }), {
          headers: headers(data.authority, { "Content-Type": "application/json" }),
          tags: { name: "authority_transition" }
        });
        classify(t, [200, 409, 422]);
      }
    });
  } else if (roll < 0.95) {
    group("petitions browse", () => {
      classify(http.get(`${BASE}/petitions?limit=10`, { headers: headers(token), tags: { name: "petition_list" } }), [200]);
      if (data.petitionId) {
        classify(http.get(`${BASE}/petitions/${data.petitionId}`, { headers: headers(token), tags: { name: "petition_detail" } }), [200]);
      }
    });
  } else {
    group("petition sign", () => {
      if (!data.petitionId) return;
      const r = http.post(`${BASE}/petitions/${data.petitionId}/signatures`, null, {
        headers: headers(token),
        tags: { name: "petition_sign" }
      });
      signLatency.add(r.timings.duration);
      // 409 = this citizen already signed: the one-signature rule working.
      classify(r, [200, 201, 409]);
    });
  }
  sleep(0.5 + Math.random());
}

export function teardown(data) {
  console.log(JSON.stringify({ petitionId: data.petitionId, users: data.tokens.length }));
}

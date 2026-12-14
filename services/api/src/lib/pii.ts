// Deterministic detection and masking of personal identifiers in public
// civic text (petition titles and descriptions).
//
// Petitions are public: a citizen who types their mobile number, e-mail,
// Aadhaar or PAN into a petition publishes it to everyone. The stored text
// is never altered -- masking is applied when the text is shown to anyone
// other than its author and staff, so nothing the citizen submitted is
// destroyed and staff can still contact them.
//
// Patterns are deliberately narrow (Indian formats, checksum where one
// exists) to keep ordinary numbers in civic text -- ward numbers, years,
// road numbers, amounts -- unmasked. Names and street addresses are not
// detected: no reliable rule exists, and a false sense of completeness is
// worse than a documented gap.

export type PiiKind = "email" | "phone" | "aadhaar" | "pan" | "vehicle" | "upi";

export type PiiMatch = { kind: PiiKind; start: number; end: number };

// Verhoeff checksum, used by Aadhaar numbers.
const D = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
  [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
  [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
  [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
  [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
  [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
  [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
  [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
  [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]
];
const P = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
  [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
  [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
  [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
  [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
  [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
  [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]
];

export const verhoeffValid = (digits: string): boolean => {
  let c = 0;
  const rev = digits.split("").reverse();
  for (let i = 0; i < rev.length; i += 1) c = D[c]![P[i % 8]![Number(rev[i])]!]!;
  return c === 0;
};

const PATTERNS: Array<{ kind: PiiKind; re: RegExp; check?: (m: string) => boolean }> = [
  { kind: "email", re: /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/g },
  // UPI handles: name@bank without a dot-TLD (e.g. someone@okaxis).
  { kind: "upi", re: /\b[A-Za-z0-9._-]{2,}@(?:ok[a-z]+|ybl|ibl|axl|paytm|upi|apl|icici|sbi|hdfcbank)\b/gi },
  // Aadhaar: 12 digits, first 2-9, optionally grouped 4-4-4, Verhoeff-valid.
  {
    kind: "aadhaar",
    re: /(?<!\d)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)/g,
    check: (m) => verhoeffValid(m.replace(/\D/g, ""))
  },
  // Indian mobile numbers: optional +91 / 91 / 0 prefix, 10 digits starting 6-9.
  { kind: "phone", re: /(?<![\d+])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)/g },
  // PAN: AAAAA9999A, fourth letter is the holder type.
  { kind: "pan", re: /\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b/g },
  // Vehicle registration: MH 12 AB 1234 and close variants.
  {
    kind: "vehicle",
    re: /\b(?:AN|AP|AR|AS|BR|CG|CH|DD|DL|GA|GJ|HP|HR|JH|JK|KA|KL|LA|LD|MH|ML|MN|MP|MZ|NL|OD|OR|PB|PY|RJ|SK|TN|TR|TS|UK|UP|WB)[ -]?\d{1,2}[ -]?[A-Z]{1,3}[ -]?\d{4}\b/g
  }
];

export const detectPii = (text: string): PiiMatch[] => {
  const found: PiiMatch[] = [];
  for (const { kind, re, check } of PATTERNS) {
    re.lastIndex = 0;
    for (const m of text.matchAll(re)) {
      const start = m.index ?? 0;
      const end = start + m[0].length;
      if (check && !check(m[0])) continue;
      if (found.some((f) => start < f.end && end > f.start)) continue; // earlier kinds win overlaps
      found.push({ kind, start, end });
    }
  }
  return found.sort((a, b) => a.start - b.start);
};

const LABEL: Record<PiiKind, string> = {
  email: "[email removed]",
  phone: "[phone number removed]",
  aadhaar: "[Aadhaar number removed]",
  pan: "[PAN removed]",
  vehicle: "[vehicle number removed]",
  upi: "[payment ID removed]"
};

export const maskPii = (text: string): string => {
  let out = "";
  let at = 0;
  for (const m of detectPii(text)) {
    out += text.slice(at, m.start) + LABEL[m.kind];
    at = m.end;
  }
  return out + text.slice(at);
};

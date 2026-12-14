import { describe, expect, it } from "vitest";
import { charWbNgrams, tfidfSimilarities } from "./text-similarity.js";

// Reference values computed with scikit-learn 1.x:
// TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
// fitted on [query, *docs]; cosine = row dot product.
const QUERY = "Install a traffic signal at the Station Road junction";
const DOCS = [
  "Traffic signal needed at Station Road crossing, accidents every week",
  "Repair the potholes on Station Road",
  "Open a public library in Ward 9"
];

describe("charWbNgrams", () => {
  it("pads each word and stays inside word boundaries", () => {
    expect(charWbNgrams("Ab cd")).toEqual([" ab", "ab ", " ab ", " cd", "cd ", " cd "]);
    expect(charWbNgrams("a")).toEqual([" a "]);
  });
});

describe("tfidfSimilarities", () => {
  it("matches the offline scikit-learn configuration", () => {
    const got = tfidfSimilarities(QUERY, DOCS);
    const expected = REFERENCE;
    got.forEach((value, i) => expect(value).toBeCloseTo(expected[i]!, 6));
  });

  it("ranks the same request above a different one in the same place", () => {
    const [same, other, unrelated] = tfidfSimilarities(QUERY, DOCS);
    expect(same!).toBeGreaterThan(other!);
    expect(other!).toBeGreaterThan(unrelated!);
  });

  it("handles empty input without NaN", () => {
    expect(tfidfSimilarities("", ["abc"])).toEqual([0]);
  });
});

const REFERENCE: number[] = [0.37683212, 0.27229539, 0.02596518];

// Character n-gram TF-IDF cosine similarity, used to suggest existing
// petitions that may ask for the same thing. Deterministic and in-process:
// no model service in the petition path.
//
// Mirrors scikit-learn's TfidfVectorizer(analyzer="char_wb",
// ngram_range=(3, 5), sublinear_tf=True) with smooth idf and L2
// normalisation, the configuration evaluated offline (CAT Safety
// Architecture Study, Civic/eval_petitions.py); the suggestion threshold
// below was chosen on the development petition set there.

export const SIMILAR_PETITION_THRESHOLD = 0.278;

/** char_wb n-grams: each whitespace-separated word padded with one space. */
export const charWbNgrams = (text: string, min = 3, max = 5): string[] => {
  const grams: string[] = [];
  for (const word of text.toLowerCase().split(/\s+/).filter(Boolean)) {
    const padded = ` ${word} `;
    for (let n = min; n <= max; n += 1) {
      // As scikit-learn: a padded word no longer than n is one n-gram, and
      // no longer n-grams are taken from it.
      if (padded.length <= n) {
        grams.push(padded);
        break;
      }
      for (let i = 0; i + n <= padded.length; i += 1) grams.push(padded.slice(i, i + n));
    }
  }
  return grams;
};

type Vector = Map<string, number>;

const termCounts = (text: string): Map<string, number> => {
  const counts = new Map<string, number>();
  for (const g of charWbNgrams(text)) counts.set(g, (counts.get(g) ?? 0) + 1);
  return counts;
};

/** Cosine similarity of `query` to each document, with idf fitted on query + documents. */
export const tfidfSimilarities = (query: string, documents: string[]): number[] => {
  const all = [query, ...documents].map(termCounts);
  const df = new Map<string, number>();
  for (const counts of all) for (const term of counts.keys()) df.set(term, (df.get(term) ?? 0) + 1);
  const n = all.length;
  const vectors: Vector[] = all.map((counts) => {
    const v: Vector = new Map();
    let norm = 0;
    for (const [term, tf] of counts) {
      const w = (1 + Math.log(tf)) * (Math.log((1 + n) / (1 + df.get(term)!)) + 1);
      v.set(term, w);
      norm += w * w;
    }
    norm = Math.sqrt(norm) || 1;
    for (const [term, w] of v) v.set(term, w / norm);
    return v;
  });
  const [q, ...docs] = vectors;
  return docs.map((d) => {
    let dot = 0;
    for (const [term, w] of q!) {
      const x = d.get(term);
      if (x !== undefined) dot += w * x;
    }
    return dot;
  });
};

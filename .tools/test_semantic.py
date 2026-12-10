"""Tests for the hybrid ranking in semantic.py (no model needed). Run: python3 .tools/test_semantic.py"""

import unittest

import semantic as sem


def row(name, text, vec):
    return (name, {"loc": "", "text": text, "vec": vec})


class Words(unittest.TestCase):
    def test_lowercase_unicode_words(self):
        self.assertEqual(sem.words("Klasa Asocjacji: {xor}, Σ(4,5)"), ["klasa", "asocjacji", "xor", "σ", "4", "5"])


class BM25(unittest.TestCase):
    def test_no_match_scores_zero(self):
        self.assertEqual(sem.bm25([["a", "b"], ["c"]], "zzz"), [0.0, 0.0])

    def test_rare_term_beats_common_term(self):
        docs = [["the", "cat"], ["the", "dog"], ["the", "xor"]]
        s = sem.bm25(docs, "the xor")
        self.assertEqual(max(range(3), key=lambda i: s[i]), 2)

    def test_empty_inputs(self):
        self.assertEqual(sem.bm25([], "x"), [])
        self.assertEqual(sem.bm25([["a"]], "!!"), [0.0])


class Hybrid(unittest.TestCase):
    def setUp(self):
        q = [1.0, 0.0]
        self.q = q
        self.rows = [row("L1.pdf", "general talk about constraints", [0.9, 0.436]),
                     row("L2.pdf", "more general talk", [0.85, 0.527]),
                     row("L3.pdf", "the {xor} constraint between two associations", [0.6, 0.8])]

    def test_exact_term_rises_but_score_stays_cosine(self):
        out = sem.hybrid(self.rows, self.q, "xor")
        names = [r[2] for r in out]
        self.assertEqual(names[0], "L3.pdf")          # exact word lifts it over a closer embedding
        self.assertAlmostEqual(out[0][0], 0.6)       # printed score is still the cosine
        self.assertTrue(out[0][1])                   # marked "exact words"
        self.assertFalse(out[1][1])

    def test_no_word_match_keeps_meaning_order(self):
        out = sem.hybrid(self.rows, self.q, "qqq")
        self.assertEqual([r[2] for r in out], ["L1.pdf", "L2.pdf", "L3.pdf"])
        self.assertFalse(any(r[1] for r in out))

    def test_file_name_counts_as_words(self):
        out = sem.hybrid(self.rows, self.q, "L2")
        self.assertEqual(out[0][2], "L2.pdf")


if __name__ == "__main__":
    unittest.main()

"""Regression tests for bugs found while building SaeimaRead.

Run:  python -m unittest discover -s tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from saeimaread import label, parse  # noqa: E402


def rule(text):
    return label.rule_labels({"text": text, "words": max(len(text.split()), 60), "interjections": 0}, "other", False)


class Positions(unittest.TestCase):
    def test_negation_is_not_support(self):
        # "atbalstīšu" used to match inside "neatbalstīšu"
        self.assertEqual(rule("Līdz ar to es neatbalstīšu šo likumprojektu.")["position"], "oppose")
        self.assertEqual(rule("Mēs neatbalstīsim šo.")["position"], "oppose")

    def test_fallback_call_is_not_the_position(self):
        # "if we don't support this, then reject the whole bill" comes from a supporter
        t = ("Tā kā es aicinu atbalstīt šo. Ja mēs šo neatbalstīsim, tad es vēlreiz aicinu noraidīt visu "
             "likumprojektu. Paldies.")
        self.assertEqual(rule(t)["position"], "support")
        self.assertEqual(rule(t)["quote"], "Tā kā es aicinu atbalstīt šo.")
        self.assertEqual(rule("Pretējā gadījumā aicinu atbalstīt otro variantu. Mēs esam pret šo.")["position"], "oppose")
        # "otherwise" after the call is only its consequence
        self.assertEqual(rule("Aicinu noraidīt, citādi nauda aizies.")["position"], "oppose")
        # a hypothetical ("if we support this, then…") is not a call to vote
        self.assertEqual(rule("Ja mēs atbalstīsim šo priekšlikumu, tad budžetā trūks divu miljonu.")["position"], "unclear")
        self.assertEqual(rule("Kas notiks, ja mēs neatbalstīsim šo iniciatīvu? Aicinu atbalstīt.")["position"], "support")
        # a plain "if" clause is not a fallback
        self.assertEqual(rule("Ja jums rūp cilvēki, aicinu neatbalstīt šo grozījumu.")["position"], "oppose")

    def test_support(self):
        self.assertEqual(rule("Mēs atbalstīsim šo likumprojektu.")["position"], "support")
        self.assertEqual(rule("Aicinu balsot “par”.")["position"], "support")

    def test_last_call_wins(self):
        self.assertEqual(rule("Es atbalstu ideju, bet aicinu noraidīt šo redakciju.")["position"], "oppose")


class Quotes(unittest.TestCase):
    def test_quote_is_verbatim_and_holds_the_call(self):
        text = "Cienījamie kolēģi! Šis budžets ir nepārdomāts un sāpīgs reģioniem. (Aplausi.) Tāpēc aicinu neatbalstīt šo budžetu."
        lab = rule(text)
        self.assertIn(lab["quote"], text)
        self.assertIn("aicinu neatbalstīt", lab["quote"])

    def test_no_bracket_fragment(self):
        text = "Labi runāts. (Daži deputāti aplaudē.) Kolēģi, es varu būt opozīcijā valdībai, bet nebūšu opozīcijā valstij, tāpēc balsošu “par”."
        self.assertFalse(rule(text)["quote"].startswith(")"))


class Speakers(unittest.TestCase):
    deps = [{"id": "13-regina-locmele", "first": "Regīna", "last": "Ločmele", "name": "Regīna Ločmele"},
            {"id": "15-julija-stepanenko", "first": "Jūlija", "last": "Stepaņenko", "name": "Jūlija Stepaņenko"},
            {"id": "15-vjaceslavs-stepanenko", "first": "Vjačeslavs", "last": "Stepaņenko", "name": "Vjačeslavs Stepaņenko"}]

    def test_changed_surname(self):
        self.assertEqual(parse.Directory(self.deps).resolve("R. Ločmele-Luņova")["id"], "13-regina-locmele")

    def test_initials_disambiguate(self):
        d = parse.Directory(self.deps)
        self.assertEqual(d.resolve("V. Stepaņenko")["id"], "15-vjaceslavs-stepanenko")
        self.assertEqual(d.resolve("J. Stepaņenko")["id"], "15-julija-stepanenko")

    def test_faction_codes(self):
        for code in ("AS", "SV/AJ", "ST!", "SASKAŅA", "KPV LV", "V"):
            self.assertTrue(parse.FACTION_CODE.fullmatch(code), code)
        self.assertFalse(parse.FACTION_CODE.fullmatch("Ministru prezidente"))
        self.assertTrue(parse.INDEPENDENT.search("pie frakcijām nepiederošs deputāts"))

    def test_faction_typos(self):
        self.assertEqual(parse.norm_faction("SASKA ŅA"), "SASKAŅA")
        self.assertEqual(parse.norm_faction("JV "), "JV")
        self.assertEqual(parse.norm_faction("KPV  LV"), "KPV LV")


class Transcript(unittest.TestCase):
    def test_appendix_is_cut(self):
        # short sitting: the appendix tables are longer than the debate
        body = "<p>Sēdes vadītājs. Sākam.</p>" + "<p>x</p>" * 5 + "<p><strong>Satura rādītājs un balsojumi</strong></p>" + "<td>Par – 50</td>" * 40
        part = parse.edited_parts(f"<article>{body}</article>")["parts"][0]["html"]
        self.assertNotIn("Satura rādītājs", part)
        self.assertIn("Sākam", part)


class Fold(unittest.TestCase):
    def test_fold(self):
        self.assertEqual(parse.fold("Ļubova Švecova"), "lubova svecova")


if __name__ == "__main__":
    unittest.main()

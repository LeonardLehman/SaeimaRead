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



class Bills(unittest.TestCase):
    def test_agenda_title_matches_bill(self):
        from saeimaread.context import match_bill
        items = [{"title": "Grozījumi “Air Baltic Corporation AS” finanšu stabilizācijas pasākumu likumā", "bill": "22/Lp15"},
                 {"title": "Grozījumi likumā “Par policiju”", "bill": "6/Lp15"}]
        self.assertEqual(match_bill('Grozījumi "Air Baltic Corporation AS" finanšu stabilizācijas pasākumu likumā', items), "22/Lp15")
        self.assertEqual(match_bill("Par likumprojekta “Grozījumi likumā “Par policiju”” nodošanu komisijām", items), "6/Lp15")
        self.assertIsNone(match_bill("Deputātu jautājumi", items))

    def test_agenda_items_with_quotes_inside(self):
        from saeimaread.context import parse_agenda
        h = ('drawDKP_Pr("6","3","Grozījumi Dzelzceļa likumā","12/Lp15","12","2DC79C15B231AA11C2258EC2003AE4AC","Deput&#257;ti A","Komisija(atbildīgā)","par 63 <b>Nod. kom.</b>","1");\n'
             'drawDKP_Pr("X","Y","Ministram "Par graudu tranzītu"","1/P15","17","558AD038832D0973C2258EC2003AE4B7","Deputāti","","","");')
        items = parse_agenda(h)
        self.assertEqual([i["bill"] for i in items], ["12/Lp15", "1/P15"])
        self.assertEqual(items[0]["result"], "par 63 Nod. kom.")
        self.assertEqual(items[0]["committee"], "Komisija")

    def test_memo_starts_at_its_heading(self):
        from saeimaread.context import memo_part
        text = "Pielikumā: anotācija uz 6 lpp.\nLikumprojekts\nGrozījumi …\n1. pants.\nANOTĀCIJA\n1. Kādēļ likums ir vajadzīgs?"
        part, found = memo_part(text)
        self.assertTrue(found)
        self.assertTrue(part.startswith("ANOTĀCIJA"))


class Promises(unittest.TestCase):
    def test_commitments(self):
        from saeimaread.promises import is_promise
        for p in ("Turpināsim samazināt darbaspēka nodokļus.", "pieņemt ģimenes stiprināšanas likumu;",
                  "Ministriju apvienošana, 13 ministriju vietā 8 spēcīgas ministrijas.", "Lielās ostas – pilnīgā valsts kontrolē."):
            self.assertTrue(is_promise(p), p)
        for p in ("Augoša Latvija", "Mūsu mērķi 14. Saeimai:", "DROŠA LATVIJA DROŠĀ EIROPĀ"):
            self.assertFalse(is_promise(p), p)

    def test_bullets_with_several_promises_split(self):
        from saeimaread.promises import extract
        prog = [{"term": 14, "year": 2022, "code": "NA", "list": "NA", "url": "u",
                 "text": "• Stiprināsim mūsu valsts austrumu robežu. Iestāsimies par Latgales vides saglabāšanu. Veicināsim Latgales sociālekonomisko izaugsmi."}]
        self.assertEqual(len(extract(prog)), 3)


class Passages(unittest.TestCase):
    def test_passages_cover_the_text_at_sentence_ends(self):
        from saeimaread.embed import passages
        text = " ".join(f"Teikums numur {i} ir šeit un tas ir pietiekami garš." for i in range(40))
        ps = passages(text)
        self.assertGreater(len(ps), 3)
        self.assertEqual(ps[0][0], 0)
        self.assertTrue(all(text[b - 1] == "." for _, b in ps))


class LLMImport(unittest.TestCase):
    def setUp(self):
        import sqlite3
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.db = Path(self.dir.name) / "t.db"
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE bills(term INT, bill TEXT)")
        con.execute("CREATE TABLE speeches(id TEXT, term INT, bill TEXT, kind TEXT, text TEXT)")
        con.execute("INSERT INTO bills VALUES(15, '22/Lp15')")
        con.execute("INSERT INTO speeches VALUES('s1', 15, '22/Lp15', 'member', 'Mēs atbalstām šo likumprojektu. Paldies.')")
        con.commit(); con.close()

    def tearDown(self):
        self.dir.cleanup()

    def answer(self, **kw):
        from saeimaread import llm
        base = {"format": llm.FORMAT, "kind": "bill", "term": 15, "bill": "22/Lp15", "model": "m",
                "sources": [{"id": "S1", "url": "https://lsm.lv/a", "title": "t", "publisher": "LSM", "type": "media"},
                            {"id": "S2", "url": "not a url"}],
                "summary": {"text": "Sum.", "sources": ["OFFICIAL:memo", "S2", "S9"]},
                "speeches": [{"id": "s1", "stance": "for", "quote": "Mēs atbalstām šo likumprojektu.",
                              "claims": [{"claim": "c", "verdict": "false", "sources": []}]},
                             {"id": "nope", "stance": "for"}]}
        base.update(kw)
        return llm.validate(llm.parse_answer("Here you go:\n```json\n" + __import__("json").dumps(base) + "\n```"), self.db)

    def test_validation(self):
        data, warnings = self.answer()
        self.assertEqual([s["id"] for s in data["sources"]], ["S1"])          # S2 has no URL
        self.assertEqual(data["summary"]["sources"], ["OFFICIAL:memo"])        # unknown refs dropped
        self.assertEqual([s["id"] for s in data["speeches"]], ["s1"])          # not part of the bill
        self.assertTrue(data["speeches"][0]["quote_ok"])
        self.assertEqual(data["speeches"][0]["claims"][0]["verdict"], "unverifiable")  # no source for "false"
        self.assertTrue(warnings)

    def test_wrong_bill_is_refused(self):
        from saeimaread import llm
        with self.assertRaises(llm.ImportError_):
            self.answer(bill="99/Lp15")



class BugFixes(unittest.TestCase):
    def test_decision_documents_are_read(self):
        # draft decisions have "Lēmumprojekta teksts", not "LP teksts"; the final law and notices are not proposals
        from saeimaread.context import pick_docs
        docs = [{"label": "Paziņojums", "url": "a"}, {"label": "[Nr. 32] Lēmumprojekta teksts: Par uzticības izteikšanu", "url": "b"},
                {"label": "Paziņojuma teksts: Par uzticības izteikšanu", "url": "c"}, {"label": "Likuma teksts: X", "url": "d"}]
        memo, text = pick_docs(docs)
        self.assertEqual(memo, [])
        self.assertEqual([d["url"] for d in text], ["b"])

    def test_signed_copies_come_last(self):
        from saeimaread.context import pick_docs
        docs = [{"label": "LP teksts: un anotācija (elektroniski parakstīts)", "url": "signed"},
                {"label": "[Nr. 64] LP teksts: un anotācija", "url": "plain"}]
        self.assertEqual([d["url"] for d in pick_docs(docs)[0]], ["plain", "signed"])

    def test_optional_step_failure_does_not_stop_the_update(self):
        from unittest import mock
        from saeimaread import update
        boom = mock.Mock(side_effect=RuntimeError("no network"))
        ok = mock.Mock()
        with mock.patch.multiple(update.crawl, main=ok), mock.patch.multiple(update.parse, main=ok), \
             mock.patch.multiple(update.context, main=boom), mock.patch.multiple(update.label, main=ok), \
             mock.patch.multiple(update.audio, main=ok), mock.patch.multiple(update.db, build=ok), \
             mock.patch.multiple(update.embed, build=boom), mock.patch.multiple(update.promises, main=ok):
            update.main(["--terms", "15"])  # context and embed fail, the rest runs
            self.assertTrue(update.db.build.called)
        with mock.patch.multiple(update.crawl, main=boom):
            with self.assertRaises(RuntimeError):  # a failed crawl must stop it
                update.main(["--terms", "15"])

    def test_mismatched_index_files_are_refused(self):
        import json
        import tempfile
        import numpy as np
        from saeimaread.embed import Index
        with tempfile.TemporaryDirectory() as d:
            np.save(Path(d) / "vectors.npy", np.zeros((3, 384), dtype=np.float16))
            (Path(d) / "passages.json").write_text(json.dumps({"model": "m", "passages": [["s", "h", 0, 5]]}), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                Index(Path(d))



class AnswerCleaning(unittest.TestCase):
    def test_inline_citations_are_removed(self):
        from saeimaread.llm import clean_text
        gemini = ("Bill 19/Lp15 amends the law[[1](https://www.google.com/url?sa=E&q=https%3A%2F%2Fvertexaisearch."
                  "cloud.google.com%2Fx)][[2](https://www.google.com/url?q=y)]. It applies from 2025[3].")
        self.assertEqual(clean_text(gemini), ("Bill 19/Lp15 amends the law. It applies from 2025.", 3))
        self.assertEqual(clean_text("See [the law](https://likumi.lv/x) 【4†source】 now [cite: 2].")[0], "See the law now.")
        self.assertEqual(clean_text("Article 11(1) and 2023/2405 stay.")[0], "Article 11(1) and 2023/2405 stay.")

    def test_redirect_sources_are_flagged(self):
        from saeimaread.llm import clean_answer
        d = {"summary": {"text": "x"}, "sources": [{"id": "S1", "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AB"},
                                                  {"id": "S2", "url": "https://likumi.lv/ta/id/1"}]}
        clean_answer(d)
        self.assertEqual([s["redirect"] for s in d["sources"]], [True, False])


if __name__ == "__main__":
    unittest.main()

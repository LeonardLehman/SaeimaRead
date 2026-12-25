"""Regression tests for bugs found while building SaeimaRead.

Run:  python -m unittest discover -s tests
"""
import re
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

    def test_new_surname_during_the_term(self):
        d = parse.Directory([{"id": "x", "first": "Jekaterina", "last": "Drelinga", "name": "Jekaterina Drelinga", "term": 14}])
        for name in ("J. Dorošķeviča", "Jekaterina Dorošķeviča", "J. Drelinga"):
            self.assertEqual((d.resolve(name) or {}).get("id"), "x", name)
        self.assertIsNone(d.resolve("A. Dorošķeviča"))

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
        self.assertEqual(parse.norm_faction("VL-TB/LNNK"), "VL–TB/LNNK")  # vote lists: hyphen, transcripts: dash
        self.assertIsNone(parse.norm_faction("."))

    def test_vote_times_in_both_date_formats(self):
        page = "<span>Datums: </span><b>{} </b></div>"
        self.assertEqual(parse.vote_time(page.format("12.11.2020 13:36:16")), "2020-11-12T13:36:16+02:00")
        self.assertEqual(parse.vote_time(page.format("11/12/2020 01:36:34 PM")), "2020-11-12T13:36:34+02:00")
        self.assertEqual(parse.vote_time(page.format("08/04/2021 12:05:25 AM")), "2021-08-04T00:05:25+03:00")
        self.assertIsNone(parse.vote_time("<b>no date</b>"))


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
        from saeimaread.bills import match_bill
        items = [{"title": "Grozījumi “Air Baltic Corporation AS” finanšu stabilizācijas pasākumu likumā", "bill": "22/Lp15"},
                 {"title": "Grozījumi likumā “Par policiju”", "bill": "6/Lp15"}]
        self.assertEqual(match_bill('Grozījumi "Air Baltic Corporation AS" finanšu stabilizācijas pasākumu likumā', items), "22/Lp15")
        self.assertEqual(match_bill("Par likumprojekta “Grozījumi likumā “Par policiju”” nodošanu komisijām", items), "6/Lp15")
        self.assertIsNone(match_bill("Deputātu jautājumi", items))

    TAX = "Grozījumi likumā “Par iedzīvotāju ienākuma nodokli”"

    def _link(self, *turns, items=None):
        from saeimaread.bills import link_sitting, norm
        items = items or [
            {"title": f"Par likumprojekta {self.TAX} (78/Lp15), nodošana komisijām iekļaušanu Saeimas sēdes darba kārtībā",
             "bill": "78/Lp15", "result": "par 15, pret 2, atturas 58", "motion": True},
            {"title": self.TAX, "bill": "28/Lp15", "result": "par 73, pret 15, atturas 0 Likums", "stage": "3"},
            {"title": self.TAX, "bill": "115/Lp15", "result": "", "stage": "1"},
            {"title": "Grozījumi Ostu likumā", "bill": "92/Lp15", "result": "", "stage": "2"}]
        titles = {"120/Lp15": {norm(self.TAX)}}
        turns = [{"kind": k, "agenda": a, "doc_nr": nr, "text": t} for k, a, nr, t in turns]
        return [b for b, _ in link_sitting(turns, [items], titles)]

    def test_same_title_number_read_out(self):
        T = self.TAX
        got = self._link(("chair", T, "28/Lp15", f"Darba kārtībā – likumprojekts “{T}” (Nr. 28/Lp15)."), ("member", T, "28/Lp15", "Kolēģi!"),
                         ("chair", T, "115/Lp15", f"Nākamais – likumprojekts “{T}” (Nr. 115/Lp15)."), ("member", T, "115/Lp15", "Labdien!"),
                         ("chair", T, "120/Lp15", f"Nākamais – likumprojekts “{T}” (Nr. 120/Lp15)."), ("member", T, "120/Lp15", "Paldies!"))
        self.assertEqual(got, ["28/Lp15"] * 2 + ["115/Lp15"] * 2 + ["120/Lp15"] * 2)

    def test_same_title_without_a_number(self):
        T, P = self.TAX, "Grozījumi Ostu likumā"
        got = self._link(
            ("chair", T, None, f"Deputāti lūdz grozīt sēdes darba kārtību un iekļaut tajā likumprojektu “{T}”."), ("member", T, None, "Par!"),
            ("chair", P, None, f"Par – 15, pret – 2, atturas – 58. Nākamais – likumprojekts “{P}”."), ("member", P, None, "Ostas."),
            ("chair", T, None, f"Nākamais – likumprojekts “{T}”, otrais lasījums."), ("member", T, None, "Nodokļi."),
            ("chair", P, None, f"Nākamais – likumprojekts “{P}”."),
            ("chair", T, None, f"Komisija rosina nodot likumprojektu “{T}” Budžeta komisijai."), ("member", T, None, "Pret!"))
        self.assertEqual(got, ["78/Lp15"] * 2 + ["92/Lp15"] * 2 + ["28/Lp15"] * 2 + ["92/Lp15"] + ["115/Lp15"] * 2)

    def test_same_title_only_one_number_read(self):
        T, P = self.TAX, "Grozījumi Ostu likumā"
        got = self._link(("chair", P, None, f"Komisija lūdz iekļaut likumprojektu “{T}” (Nr. 115/Lp15). Strādājam ar “{P}”."),
                         ("chair", T, None, f"Nākamais – likumprojekts “{T}”. Strādājam pirmajā lasījumā."), ("member", T, None, "Ģimenes."))
        self.assertEqual(got, ["92/Lp15", "115/Lp15", "115/Lp15"])

    def test_alternative_bill_debated_together(self):
        T = "Grozījumi Krimināllikumā"
        items = [{"title": T, "bill": "1289/Lp13", "result": "par 9, pret 50, atturas 8 Noraidīts", "stage": "2"},
                 {"title": T, "bill": "1498/Lp13", "result": "par 76, pret 0, atturas 0 Pieņemts", "stage": "2"}]
        got = self._link(("chair", T, None, f"Darba kārtībā – likumprojekts “{T}” un alternatīvais likumprojekts “{T}”."), ("member", T, None, "!"),
                         ("chair", T, None, "Par – 9, pret – 50, atturas – 8. Par – 76, pret un atturas – nav."), items=items)
        self.assertEqual(got, ["1498/Lp13"] * 3)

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

    def test_newest_answer_of_each_ai_is_kept(self):
        from unittest import mock

        from saeimaread import llm
        with mock.patch.object(llm, "STORE", Path(self.dir.name) / "enr"):
            for model, source in (("Gemini", "file"), ("Gemini", "file"), ("Claude Opus 5.5", "api"), ("Claude Opus 5.5", "paste")):
                data, w = self.answer(model=model)
                data["_source"] = source
                llm.store(data, w, "x")
            got = llm.answers("bill", "15-22_Lp15")
            self.assertEqual(sorted((a["model"], a["_source"]) for a in got),
                             [("Claude Opus 5.5", "api"), ("Claude Opus 5.5", "paste"), ("Gemini", "file")])
            self.assertEqual(len(llm.listing()), 4)                  # older answers stay listed
            self.assertEqual(llm.latest("bill", "15-22_Lp15")["_source"], "paste")


    def test_pasted_export_and_empty_answers_are_refused(self):
        import json

        from saeimaread import llm
        export = "# SaeimaRead export: x\n\n## RETURN FORMAT\n```json\n" + json.dumps(llm.PROMISES_TEMPLATE) + "\n```"
        with self.assertRaises(llm.ImportError_):
            llm.parse_answer(export)
        promises = [{"id": "15-na-001", "term": 15, "code": "NA"}]
        empty = {**llm.PROMISES_TEMPLATE, "term": 15, "party": "NA"}   # the template's placeholder id is unknown
        with self.assertRaises(llm.ImportError_):
            llm.validate(json.loads(json.dumps(empty)), self.db, promises)
        ok = {**empty, "promises": [{"id": "15-na-001", "status": "no_action", "explanation": "x", "evidence": []}]}
        data, _ = llm.validate(json.loads(json.dumps(ok)), self.db, promises)
        self.assertEqual(data["model"], "unknown model")                 # placeholder model name not kept

    def test_wrongly_shaped_fields_are_refused_or_dropped(self):
        import copy

        from saeimaread import llm
        good, _ = self.answer()
        good = {k: v for k, v in good.items() if not k.startswith("_")}
        for key in good:  # never an error of the program's own
            for bad in (None, 5, True, "x", [1], [[1]], {"a": 1}, [{"id": [1]}], 10**30, float("inf")):
                try:
                    self.answer(**{**copy.deepcopy(good), key: bad})
                except llm.ImportError_:
                    pass
        # one value without the brackets counts as a list of one
        data, warnings = self.answer(summary={"text": "t", "sources": "OFFICIAL:memo"})
        self.assertEqual((data["summary"]["sources"], [w for w in warnings if "summary" in w]), (["OFFICIAL:memo"], []))

    def test_app_fields_cannot_be_imported(self):
        data, _ = self.answer(_usage={"cost": 0}, _source="api", _model_id="x")
        self.assertFalse([k for k in data if k.startswith("_") and k != "_key"])


class Secrets(unittest.TestCase):
    def test_key_file_and_env_are_git_ignored(self):
        from saeimaread import ask
        root = Path(__file__).resolve().parent.parent
        rel = ask.KEY_FILE.relative_to(root).parent.as_posix() + "/"
        for f in (".gitignore", ".dockerignore"):
            lines = (root / f).read_text(encoding="utf-8").split()
            self.assertIn(rel, lines, f)
            self.assertIn(".env", lines, f)
            self.assertIn("data/claude-queue/", lines, f)   # prompts and Claude Code output
            self.assertIn("data/settings/", lines, f)

    def test_bad_key_is_refused_before_any_call(self):
        from unittest import mock

        from saeimaread import ask
        with mock.patch.object(ask, "_client") as c:
            for bad in ("", "short", "sk-ant with spaces and more text", "sk-ant-\nnewline-0123456789abcdef"):
                with self.assertRaises(ValueError):
                    ask.save_key(bad)
            c.assert_not_called()


class AskClaude(unittest.TestCase):
    """A Claude API run with a fake client: paused turns are continued, the answer is checked and stored."""

    def fake_client(self, replies):
        from types import SimpleNamespace as NS
        from unittest import mock

        def usage(searches):
            return NS(input_tokens=1000, output_tokens=500, cache_creation_input_tokens=0, cache_read_input_tokens=0,
                      server_tool_use=NS(web_search_requests=searches))

        class Stream:
            def __init__(self, stop, text, searches):
                self.events = [NS(type="content_block_start", content_block=NS(type="server_tool_use", name="web_search"))] * searches
                self.msg = NS(stop_reason=stop, model="claude-opus-5-5", usage=usage(searches), container=None,
                              content=[NS(type="text", text=text)])

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def __iter__(self):
                return iter(self.events)

            def get_final_message(self):
                return self.msg

        streams = iter(Stream(*r) for r in replies)
        client = mock.Mock()
        client.beta.messages.stream.side_effect = lambda **kw: next(streams)
        return client

    def run_job(self, replies, key="15-22_Lp15", cancel=False):
        import json
        import tempfile
        from unittest import mock

        from saeimaread import ask, llm
        with tempfile.TemporaryDirectory() as d, mock.patch.object(llm, "STORE", Path(d)), \
                mock.patch.object(ask, "_client", return_value=self.fake_client(replies)):
            job = {"kind": "bill", "key": key, "engine": "api", "model_id": "claude-opus-5-5", "effort": "high", "cost": None, "started": 0, "searches": 0, "chars": 0, "phase": "", "_cancel": cancel}

            def check(data):
                data["_key"] = f"{data['term']}-{data['bill'].replace('/', '_')}"
                return data, []

            def work(j):
                texts, model_id, usage = ask._call(j, "export")
                ask._finish(j, texts, check, model_id, usage)
            ask._work(job, work)
            stored = [json.loads(f.read_text(encoding="utf-8")) for f in Path(d).glob("*/*/*.json")]
        return job, stored

    ANSWER = '```json\n{"format": "saeimaread-enrichment/1", "kind": "bill", "term": 15, "bill": "22/Lp15", "model": "me"}\n```'

    def test_paused_turn_is_continued_and_answer_stored(self):
        job, stored = self.run_job([("pause_turn", "Searching…", 3), ("end_turn", self.ANSWER, 2)])
        self.assertEqual(job["status"], "done", job.get("error"))
        self.assertEqual(job["searches"], 5)
        self.assertEqual(stored[0]["model"], "Claude Opus 5.5")
        self.assertEqual(stored[0]["_source"], "api")
        self.assertEqual(stored[0]["_usage"]["web_search_requests"], 5)
        self.assertAlmostEqual(stored[0]["_usage"]["cost"], 2000 * 4e-6 + 1000 * 20e-6 + 5 * 0.01)

    def test_answer_for_another_bill_is_refused(self):
        job, stored = self.run_job([("end_turn", self.ANSWER, 0)], key="15-99_Lp15")
        self.assertEqual(job["status"], "error")
        self.assertFalse(stored)

    def test_refusal_and_cancel(self):
        job, _ = self.run_job([("refusal", "", 0)])
        self.assertIn("declined", job["error"])
        job, stored = self.run_job([("end_turn", self.ANSWER, 1)], cancel=True)
        self.assertEqual(job["status"], "cancelled")
        self.assertFalse(stored)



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

    def own_lock(self):
        import tempfile
        from unittest import mock
        from saeimaread import lock
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return mock.patch.object(lock, "PATH", Path(d.name) / "update.lock")

    def test_optional_step_failure_does_not_stop_the_update(self):
        from unittest import mock
        from saeimaread import update
        boom = mock.Mock(side_effect=RuntimeError("no network"))
        ok = mock.Mock()
        with mock.patch.multiple(update.crawl, main=ok), mock.patch.multiple(update.parse, main=ok), \
             mock.patch.multiple(update.context, main=boom), mock.patch.multiple(update.label, main=ok), \
             mock.patch.multiple(update.audio, main=ok), mock.patch.multiple(update.db, build=ok), \
             mock.patch.multiple(update.embed, build=boom), mock.patch.multiple(update.promises, main=ok), self.own_lock():
            update.main(["--terms", "15"])  # context and embed fail, the rest runs
            self.assertTrue(update.db.build.called)
        with mock.patch.multiple(update.crawl, main=boom), self.own_lock():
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


class ClaudeCodeBridge(unittest.TestCase):
    """The app's side of the Claude Code bridge, against a fake bridge that follows the same file protocol."""

    def run_bridge(self, events, exit_code=0, err=""):
        import json
        import tempfile
        import threading
        import time
        from unittest import mock

        from saeimaread import claude_code
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        q = Path(d.name)
        (q / "bridge.json").write_text(json.dumps({"time": time.time(), "claude": True, "version": "9.9"}), encoding="utf-8")
        seen = {}

        def fake():
            for _ in range(200):
                for req in q.glob("*.request.json"):
                    jid = req.name.split(".")[0]
                    started = q / f"{jid}.started.json"
                    req.rename(started)
                    seen["req"] = json.loads(started.read_text(encoding="utf-8"))
                    seen["prompt"] = (q / f"{jid}.prompt.md").read_text(encoding="utf-8")
                    (q / f"{jid}.out.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
                    (q / f"{jid}.err.txt").write_text(err, encoding="utf-8")
                    (q / f"{jid}.done.json").write_text(json.dumps({"exit": exit_code}), encoding="utf-8")
                    return
                time.sleep(0.05)
        t = threading.Thread(target=fake)
        t.start()
        got = []
        with mock.patch.object(claude_code, "QUEUE", q):
            try:
                res = claude_code.call("the export", "system", "high", got.append, timeout=20)
            finally:
                t.join()
        self.assertEqual(sorted(p.name for p in q.iterdir()), ["bridge.json"])   # the run's files are cleaned up
        return res, got, seen

    def test_answer_and_progress(self):
        from saeimaread import claude_code
        search = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch", "input": {}}]}}
        result = {"type": "result", "subtype": "success", "is_error": False, "result": "{}", "total_cost_usd": 1.2,
                  "modelUsage": {"claude-haiku-5-5": {"outputTokens": 9000}, "claude-opus-5-6": {"outputTokens": 900}}}
        res, got, seen = self.run_bridge([{"type": "system", "subtype": "init"}, search, result])
        self.assertEqual(res["result"], "{}")
        self.assertEqual(sum(len(claude_code.web_calls(e)) for e in got), 1)
        self.assertEqual(claude_code.model_of(res), "claude-opus-5-6")   # not Haiku, which only digests web pages
        self.assertEqual(claude_code.model_of({"modelUsage": {"claude-haiku-5-5": {"outputTokens": 9000},
                                                              "claude-opus-5-6[1m]": {"outputTokens": 10}}}), "claude-opus-5-6[1m]")
        self.assertEqual(seen["prompt"], "the export")
        self.assertEqual((seen["req"]["model"], seen["req"]["fallback"]), ("claude-opus-5-6", "claude-sonnet-5-6"))
        # Haiku chosen: its own answer, though the digests of web pages are by Haiku too
        self.assertEqual(claude_code.model_of({"modelUsage": {"claude-haiku-5-5": {"outputTokens": 10}}}, "claude-haiku-5-5"), "claude-haiku-5-5")

    def stopped(self, picked_up, **kw):
        """Start a run that never ends and stop it: what the bridge finds in the folder after call() has returned."""
        import json
        import tempfile
        import threading
        import time
        from unittest import mock

        from saeimaread import claude_code
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        q = Path(d.name)
        (q / "bridge.json").write_text(json.dumps({"time": time.time(), "claude": True}), encoding="utf-8")

        def take():
            while not (reqs := list(q.glob("*.request.json"))):
                time.sleep(0.02)
            reqs[0].rename(q / (reqs[0].name.split(".")[0] + ".started.json"))
        if picked_up:
            threading.Thread(target=take, daemon=True).start()
        with mock.patch.object(claude_code, "QUEUE", q):
            try:
                claude_code.call("x", "y", **kw)
            except (InterruptedError, claude_code.CodeError) as e:
                error = e
        return q, error

    def test_stop_reaches_the_bridge(self):
        import time
        polls = iter([False])
        for kw, kind in (({"cancelled": lambda: next(polls, True)}, InterruptedError), ({"timeout": 0.5}, RuntimeError)):
            q, error = self.stopped(True, **kw)
            self.assertIsInstance(error, kind)
            time.sleep(1.2)  # the bridge looks every 0.7 seconds
            signal = list(q.glob("*.cancel"))
            self.assertEqual(len(signal), 1)   # still there for it to find
            (q / signal[0].name.replace(".cancel", ".done.json")).write_text("{}", encoding="utf-8")
            for _ in range(40):
                if not list(q.glob("*.cancel")):
                    break
                time.sleep(0.1)
            self.assertEqual([p.name for p in q.iterdir()], ["bridge.json"])   # and gone once the run has ended

    def test_stop_before_it_started(self):
        q, _ = self.stopped(False, cancelled=lambda: True)
        self.assertEqual([p.name for p in q.iterdir()], ["bridge.json"])   # the request is withdrawn, so it never runs

    def test_signed_out_is_explained(self):
        from saeimaread import claude_code
        bad = {"type": "result", "subtype": "success", "is_error": True,
               "result": "Failed to authenticate: OAuth session expired and could not be refreshed"}
        with self.assertRaises(claude_code.CodeError) as e:
            self.run_bridge([bad])
        self.assertIn("/login", str(e.exception))

    def test_no_bridge(self):
        import tempfile
        from unittest import mock

        from saeimaread import claude_code
        with tempfile.TemporaryDirectory() as d, mock.patch.object(claude_code, "QUEUE", Path(d)):
            with self.assertRaises(claude_code.CodeError) as e:
                claude_code.call("x", "y")
        self.assertIn("launch.cmd", str(e.exception))

    def test_default_engine_is_claude_code(self):
        import tempfile
        from unittest import mock

        from saeimaread import ask
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ask, "SETTINGS", Path(d) / "claude.json"):
            self.assertEqual(ask.engine(), "code")
            ask.set_engine("api")
            self.assertEqual(ask.engine(), "api")

    def test_model_and_effort_choice(self):
        import tempfile
        from unittest import mock

        from saeimaread import ask, claude_code
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ask, "SETTINGS", Path(d) / "claude.json"), \
                mock.patch.object(ask, "_jobs", {}), mock.patch.object(ask.threading, "Thread"):
            self.assertEqual(ask.choice(), ("claude-opus-5-6", "auto"))
            self.assertEqual([ask._launch(k, "x", "x", "", None)["effort"] for k in ("bill", "archive")], ["high", "medium"])
            ask._jobs.clear()
            ask.set_choice("claude-sonnet-5-6", "xhigh")
            ask.set_engine("api")  # does not forget the choice
            self.assertEqual(ask.choice(), ("claude-sonnet-5-6", "xhigh"))
            job = ask._launch("bill", "x", "x", "", None)
            ask.set_choice(effort="low")  # a run that is going keeps its own
            self.assertEqual((job["model_id"], job["effort"]), ("claude-sonnet-5-6", "xhigh"))
            for bad in ({"model": "claude-x; rm"}, {"effort": "huge"}):
                with self.assertRaises(ValueError):
                    ask.set_choice(**bad)
            self.assertEqual(ask.choice(), ("claude-sonnet-5-6", "low"))
            ask.SETTINGS.write_text('{"model": "gone", "effort": 7}', encoding="utf-8")
            self.assertEqual(ask.choice(), ("claude-opus-5-6", "auto"))
        self.assertEqual(set(ask.MODELS), set(claude_code.FALLBACK))
        self.assertLessEqual(set(ask.MODELS), set(ask.NAMES))
        client = mock.Mock()
        client.messages.count_tokens.return_value.input_tokens = 20000
        high = {}
        with mock.patch.object(ask, "engine", return_value="api"), mock.patch.object(ask, "_client", return_value=client):
            for m, e in (("claude-opus-5-6", "high"), ("claude-opus-5-6", "max"), ("claude-sonnet-5-6", "high"), ("claude-haiku-5-5", "high")):
                with mock.patch.object(ask, "choice", return_value=(m, e)):
                    r = ask.estimate("x")
                self.assertEqual((r["model_id"], r["effort"]), (m, e))
                self.assertLess(r["low"], r["high"])
                high[m, e] = r["high"]
        self.assertEqual(client.messages.count_tokens.call_args.kwargs["model"], "claude-haiku-5-5")
        costs = list(high.values())
        self.assertTrue(costs[1] > costs[0] > costs[2] > costs[3], costs)
        r = ask._request("x", effort="max", model="claude-haiku-5-5")
        self.assertEqual((r["model"], r["output_config"], r["max_tokens"]), ("claude-haiku-5-5", {"effort": "max"}, 128000))
        u = {"input_tokens": 100_000, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "web_search_requests": 0}
        self.assertAlmostEqual(ask.cost(u, "claude-haiku-5-5"), 0.01)
        self.assertAlmostEqual(ask.cost({**u, "input_tokens": 200_000}, "claude-haiku-5-5"), 0.1)  # the long-prompt price


class SpeakerNames(unittest.TestCase):
    """Who a turn in the transcript belongs to."""

    def directory(self):
        from saeimaread.parse import Directory
        names = [("Ivars", "Zariņš"), ("Arturs Krišjānis", "Kariņš"), ("Hosams", "Abu Meri"), ("Raivis", "Kalējs"), ("Ritvars", "Jansons")]
        return Directory([{"id": f"14-{l}", "name": f"{f} {l}", "first": f, "last": l, "faction_now": "JV", "term": 14} for f, l in names])

    def test_guests_are_not_taken_for_deputies(self):
        d = self.directory()
        self.assertIsNone(d.resolve("S. Kariņš", outsider=True))
        self.assertIsNone(d.resolve("J. Jansons", outsider=True))
        self.assertEqual(d.resolve("R. Jansons")["name"], "Ritvars Jansons")
        self.assertEqual(d.resolve("K. Kariņš")["name"], "Arturs Krišjānis Kariņš")   # known by the second first name
        self.assertNotEqual((d.resolve("A. K. Kariņš") or {}).get("name"), "Ivars Zariņš")

    def test_two_word_surname(self):
        name, _, rest = self.directory().slip("H. Abu Meri (JV). Labdien, kolēģi!")
        self.assertEqual((name.replace(" ", ""), rest.strip()), ("HosamsAbuMeri", "Labdien, kolēģi!"))

    def test_dates_in_titles(self):
        from saeimaread.crawl import parse_date, sitting_date
        self.assertEqual(sitting_date("14. Saeimas ziemas sesijas sēde 2023. gada 8. un 9. martā"), "2023-03-08")
        self.assertEqual(parse_date("Atbilžu sniegšana 202 6 . gada 3 . decembrī"), "2026-12-03")


class Labels(unittest.TestCase):
    def topic(self, text):
        from saeimaread.label import topic_counts
        return {k for k, n in topic_counts(text).items() if n}

    def test_keywords_mean_what_they_say(self):
        self.assertNotIn("tax", self.topic("Vidējais vecums šajā vidē"))
        self.assertIn("tax", self.topic("VID pārbauda uzņēmumu"))
        self.assertNotIn("defence", self.topic("Dzīvnieku aizsardzības likums un sociālās drošības pabalsts"))
        self.assertIn("defence", self.topic("Aizsardzības ministrija un valsts drošība"))
        self.assertNotIn("migration", self.topic("Mums trūkst vīzijas"))
        self.assertNotIn("education", self.topic("Izglītības, kultūras un zinātnes komisija"))

    def test_oaths_and_reports_are_no_debate(self):
        from saeimaread.label import rule_labels
        say = lambda t: rule_labels({"text": t, "words": len(t.split()), "agenda_title": "", "interjections": 0, "applause": 0}, "other", False)["role"]  # noqa: E731
        self.assertEqual(say("Es, uzņemoties Saeimas deputāta amata pienākumus, Latvijas tautas priekšā zvēru būt uzticīgs Latvijai, stiprināt tās "
                             "suverenitāti un latviešu valodu kā vienīgo valsts valodu, aizstāvēt Latviju kā neatkarīgu un demokrātisku valsti."), "procedural")
        self.assertEqual(say("Kolēģi! " + "Vārds " * 90 + "1. – deputāta Bērziņa priekšlikums. Komisijā nav atbalstīts. 2. – Juridiskā biroja priekšlikums. "
                             "Komisijā ir atbalstīts. Aicinu atbalstīt likumprojektu otrajā lasījumā."), "rapporteur")
        self.assertEqual(say("Kolēģi! " + "Manuprāt, šis ir slikts likums, jo tas kaitē cilvēkiem. " * 12), "debate")


class Births(unittest.TestCase):
    def test_namesakes_are_told_apart_by_their_terms(self):
        from saeimaread.crawl import match_births
        row = lambda p, year, term, name="Andris Bērziņš": {"p": {"value": p}, "b": {"value": f"{year}-01-01T00:00:00Z"}, "lv": {"value": name}} | ({"term": {"value": f"{term}th Saeima"}} if term else {})
        rows = [row("pm", 1951, 9), row("pm", 1951, 10), row("president", 1944, 10), *(row("doctor", 1955, t) for t in range(7, 13)),
                row("minister", 1963, 11, "Andris Vilks"), row("minister", 1963, 12, "Andris Vilks"), row("other", 1962, 12, "Andris Vilks"),
                row("a", 1950, 12, "Jānis Ozols"), row("b", 1960, 12, "Jānis Ozols"), row("c", 1970, None, "Anna Liepa")]
        got = match_births(rows, {"andris berzins": {7, 8, 9, 10, 11, 12, 14}, "andris vilks": {12}, "janis ozols": {12}, "anna liepa": {13}, "nav tada": {12}})
        self.assertEqual({k: v["year"] for k, v in got.items()}, {"andris berzins": 1955, "andris vilks": 1962, "anna liepa": 1970})


class Relink(unittest.TestCase):
    def test_a_vote_is_read_once(self):
        """Titania gave the votes of 10 December 2026 new ids a week later; the old pages were still on disk."""
        import tempfile

        from saeimaread import parse
        old, new, again = "A" * 32, "B" * 32, "C" * 32
        page = 'Datums: 10.12.2026 09:06:00 Balsošanas motīvs: Par <x>voteFullListByNames=["1\xa4Ozols Jānis\xa4JV\xa4Par"];'
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for u in (old, new, again):
                (d / f"{u}.html").write_bytes(page.encode("utf-8").replace("\xa4".encode("utf-8"), b"\xa4"))
            (d / "agenda.html").write_text("".join(f'addVotesLink("{i * 32}","{u}");' for i, u in (("1", new), ("2", again))), encoding="utf-8")
            self.assertEqual([(v["id"], v["totals"]["Par"]) for v in parse.parse_votes(d)], [(new, 1)])

    def test_answers_follow_their_speeches(self):
        import sqlite3
        import tempfile

        from saeimaread import db, relink
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            long = "Cienījamie kolēģi, šis likumprojekts skar katru ģimeni un tāpēc par to ir jārunā daudz plašāk nekā līdz šim"
            said = {"a": [("15-2026-12-17-reg-u-0001", "A", "Labdien!"), ("15-2026-12-17-reg-u-0002", "B", long), ("15-2026-12-17-reg-u-0003", "C", "Pavisam cits teksts, kura vairs nav nekur"),
                          ("15-2026-12-17-reg-u-0004", "D", "Pirmā daļa no garas runas, kas agrāk bija pārdalīta divās daļās")],
                    "b": [("15-2026-12-17-reg-0001", "X", "Jauna runa"), ("15-2026-12-17-reg-0002", "A", "Labdien!"), ("15-2026-12-17-reg-0003", "B", long.replace("plašāk", "vairāk")),
                          ("15-2026-12-17-reg-0004", "D", "Pirmā daļa no garas runas, kas agrāk bija pārdalīta divās daļās. " + "Un te ir otrā daļa. " * 9)]}
            for name, rows in said.items():
                con = sqlite3.connect(d / name)
                con.executescript(db.SCHEMA)
                con.execute("INSERT INTO sittings(id, term, date) VALUES('s',15,'2026-12-17')")
                con.executemany("INSERT INTO speeches(id, sitting_id, term, date, speaker, text, words) VALUES(?,'s',15,'2026-12-17',?,?,?)", [(i, s, t, len(t.split())) for i, s, t in rows])
                con.commit()
                con.close()
            f = d / "store" / "bill" / "15-1_Lp15" / "x.json"
            f.parent.mkdir(parents=True)
            f.write_text('["15-2026-12-17-reg-u-0001", "SPEECH:15-2026-12-17-reg-u-0002", "15-2026-12-17-reg-u-0003", "15-2026-12-17-reg-u-0004"]', encoding="utf-8")
            relink.apply(relink.moves(d / "a", d / "b", d / "store"), d / "store")
            want = '["15-2026-12-17-reg-0002", "SPEECH:15-2026-12-17-reg-0003", "15-2026-12-17-reg-u-0003-lost", "15-2026-12-17-reg-0004"]'
            self.assertEqual(f.read_text(encoding="utf-8"), want)
            self.assertEqual(relink.moves(d / "a", d / "b", d / "store"), {})   # nothing left to do


class DataFixes(unittest.TestCase):
    def test_attendance_checks_are_not_votes(self):
        from saeimaread import db
        self.assertTrue(db.is_registration(["Reģistrējies", "Nereģistrējies"]))
        self.assertFalse(db.is_registration(["Par", "Pret", "Nebalsoja"]))

    def test_renamed_deputy_is_one_person_but_namesakes_stay_apart(self):
        from saeimaread import db
        self.assertEqual(db.person_key("Regīna Ločmele-Luņova"), db.person_key("Regīna Ločmele"))
        self.assertNotEqual(db.person_key("Janīna Kursīte-Pakule"), db.person_key("Janīna Kursīte"))


class Votes(unittest.TestCase):
    def db_with(self, *votes):
        """votes: (kind of vote, {deputy: (faction, choice)})"""
        import sqlite3

        from saeimaread import db
        con = sqlite3.connect(":memory:")
        con.executescript(db.SCHEMA)
        for nr, casts in enumerate(votes, 1):
            con.execute("INSERT INTO votes VALUES(?,?,?,14,?,?,?,0,0,0,0)", (nr, str(nr), "s", "2023-01-01T10:00:00", "m", None))
            con.executemany("INSERT INTO vote_casts VALUES(?,?,?,?)", [(nr, p, f, v) for p, (f, v) in casts.items()])
        db.voting(con)
        return con

    def test_majority_rebels_and_agreement(self):
        con = self.db_with(
            {"a": ("JV", "Par"), "b": ("JV", "Par"), "c": ("JV", "Pret"), "d": ("NA", "Pret"), "e": ("NA", "Nebalsoja")},
            {"a": ("JV", "Par"), "b": ("JV", "Pret"), "c": ("JV", "Nebalsoja"), "d": ("NA", "Par"), "e": ("NA", "Par")})
        self.assertEqual(con.execute("SELECT person, nr, vote, party_vote FROM rebels").fetchall(), [("c", 1, "Pret", "Par")])
        self.assertEqual(con.execute("SELECT majority FROM party_votes WHERE nr=2 AND faction='JV'").fetchone(), (None,))  # a tie is no line
        self.assertEqual(con.execute("SELECT n, same FROM agreement WHERE a='a' AND b='d'").fetchone(), (2, 1))
        self.assertEqual(con.execute("SELECT votes, \"cast\" FROM voting_stats WHERE person='e'").fetchone(), (2, 1))

    def test_absence_counts_but_not_the_time_without_a_seat(self):
        from saeimaread import db
        days = [f"2023-01-{i:02}" for i in range(1, 13)]
        seen = {d: {"always"} for d in days}
        for i in (0, 1, 4):
            seen[days[i]].add("absent")      # missed two days in between
        for i in (0, 11):
            seen[days[i]].add("minister")    # gave up the seat and came back
        held = db.in_office(seen)
        self.assertEqual((len(held["always"]), len(held["absent"]), len(held["minister"])), (12, 5, 2))

    def test_attendance_checks_are_no_votes(self):
        con = self.db_with({"a": ("JV", "Reģistrējies"), "b": ("JV", "Nereģistrējies")})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM party_votes").fetchone(), (0,))

    def test_bill_number_in_the_title(self):
        from saeimaread.db import bill_in
        self.assertEqual(bill_in("Par priekšlikumu Nr.4. Grozījumi Saeimas kārtības rullī (1588/Lp14), 2.lasījums"), "1588/Lp14")
        self.assertIsNone(bill_in("Par A (1/Lp14) un B (2/Lp14)"))
        self.assertIsNone(bill_in("Deputātu klātbūtnes reģistrācija"))


    def test_a_sitting_can_run_over_several_days(self):
        s = parse.add_until([{"term": 14, "date": d} for d in ("2025-12-03", "2025-12-11", "2025-12-13")] + [{"term": 13, "date": "2025-12-04"}])
        self.assertEqual([x["until"] for x in s], ["2025-12-06", "2025-12-12", "2025-12-16", "2025-12-07"])

    def test_votes_of_the_second_day_stay_with_the_sitting(self):
        from unittest import mock

        from saeimaread import votes
        vote = lambda i, day: {"id": i, "time": f"{day}T12:00:00+02:00"}  # noqa: E731
        agendas = [{"2025-12-03": [vote("a", "2025-12-03")], "2025-12-04": [vote("b", "2025-12-04")], "2025-12-11": [vote("c", "2025-12-11")]},
                   {"2025-12-04": [vote("d", "2025-12-04")], None: [{"id": "e", "time": None}]}]  # another agenda, no transcript
        with mock.patch.dict(votes._days, {14: agendas}, clear=True):
            got = votes.of_sitting(14, "2025-12-03", "2025-12-06")
            self.assertEqual([[v["id"] for v in g] for g in got], [["a", "b"]])
            self.assertEqual([v["id"] for v in votes.unplaced(14, {"a", "b", "c"})], ["d", "e"])

    def test_results_of_the_second_day_are_matched(self):
        from saeimaread.label import align_votes
        t = {"Par": 60, "Pret": 20, "Atturas": 0}
        votes = [{"id": d, "time": f"{d}T12:00:00+02:00", "totals": t} for d in ("2025-12-03", "2025-12-04", "2025-12-11")]
        said = [{"par": 60, "pret": 20}] * 3
        self.assertEqual(len(align_votes(said, votes, "2025-12-03")), 1)
        self.assertEqual([v["id"] for _, v in align_votes(said, votes, "2025-12-03", "2025-12-06")], ["2025-12-03", "2025-12-04"])

    def test_vote_without_a_sitting_is_stored_once(self):
        import sqlite3

        from saeimaread import db
        con = sqlite3.connect(":memory:")
        con.executescript(db.SCHEMA)
        v = {"id": "x", "time": "2025-12-04T12:00:00+02:00", "motive": None, "totals": {"Par": 1, "Pret": 0, "Atturas": 0, "Nebalsoja": 0},
             "votes": [{"name": "Anna Bērziņa", "faction": "JV", "vote": "Par"}]}
        self.assertEqual([db.store_vote(con, None, 14, v), db.store_vote(con, "s", 14, v)], [True, False])
        self.assertEqual(con.execute("SELECT sitting_id, motive FROM votes").fetchall(), [(None, "")])


class Archive(unittest.TestCase):
    PLAN = {"phrases": ["x"], "words": [], "people_names": [], "parties": [], "from": None, "to": None, "unknown_people": []}

    def check(self, answer):
        import sqlite3
        import tempfile

        from saeimaread import archive
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.db"
            con = sqlite3.connect(path)
            con.execute("CREATE TABLE speeches(id TEXT, text TEXT)")
            con.execute("INSERT INTO speeches VALUES('s1', 'Kolēģi! Latvijai ir vajadzīga nacionālā aviokompānija. Paldies.')")
            con.commit()
            con.close()
            return archive.check({"kind": "archive", **answer}, "Kas?", "lv", self.PLAN, [{"id": "s1", "passage": "Latvijai"}], path)

    def test_statement_without_a_real_quote_is_deleted(self):
        good = {"text": "Vajag.", "quotes": [{"speech": "s1", "quote": "Latvijai ir vajadzīga nacionālā aviokompānija"}]}
        data, warnings = self.check({"answered": "yes", "short": "Jā.", "points": [
            good, {"text": "Nevajag.", "quotes": [{"speech": "s1", "quote": "Latvijai nav vajadzīga aviokompānija"}]},
            {"text": "Cits.", "quotes": [{"speech": "s9", "quote": "Latvijai ir vajadzīga nacionālā aviokompānija"}]}]})
        self.assertEqual([p["text"] for p in data["points"]], ["Vajag."])
        self.assertEqual(sum(w.startswith("dropped") for w in warnings), 2)
        self.assertTrue(data["read"][0]["used"])

    def test_answer_with_no_real_quote_is_refused(self):
        from saeimaread.llm import ImportError_
        with self.assertRaises(ImportError_):
            self.check({"answered": "yes", "points": [{"text": "Nevajag.", "quotes": [{"speech": "s1", "quote": "tā nav teikts nekur"}]}]})

    def test_question_key_keeps_the_languages_apart(self):
        from saeimaread.archive import key_of
        self.assertEqual(key_of("Kas ir airBaltic?", "lv"), key_of("kas ir airbaltic", "lv"))
        self.assertNotEqual(key_of("Kas ir airBaltic?", "lv"), key_of("Kas ir airBaltic?", "en"))


class Latvian(unittest.TestCase):
    STATIC = Path(__file__).resolve().parent.parent / "app" / "static"

    def texts(self, src):
        """The keys of every L`…` in app.js, as i18n.js builds them."""
        import re
        keys = []

        def template(i):  # i: just after the opening backtick
            out, n = "", 0
            while src[i] != "`":
                if src.startswith("${", i):
                    out, i, n = out + "{%d}" % n, code(i + 2), n + 1
                else:
                    step = 2 if src[i] == "\\" else 1
                    out, i = out + src[i:i + step], i + step
            return out, i + 1

        def code(i):  # to just after the } that ends a template's value
            depth = 0
            while True:
                c = src[i]
                if c == "`":
                    tagged = re.search(r"(?<![\w.$])L$", src[max(0, i - 3):i])
                    text, i = template(i + 1)
                    if tagged:
                        keys.append(re.sub(r"\s+", " ", text))
                    continue
                if c in "'\"":
                    i += 1
                    while src[i] != c:
                        i += 2 if src[i] == "\\" else 1
                elif c == "{":
                    depth += 1
                elif c == "}":
                    if not depth:
                        return i + 1
                    depth -= 1
                i += 1

        for m in re.finditer(r"(?<![\w.$])L`", src):
            text, _ = template(m.end())
            keys.append(re.sub(r"\s+", " ", text))
        return set(keys)

    def test_every_text_has_a_latvian_version(self):
        import json
        import re
        lv = {json.loads(a): json.loads(b) for a, b in re.findall(
            r'^ ("(?:[^"\\]|\\.)*"):\s*("(?:[^"\\]|\\.)*"),$', (self.STATIC / "lv.js").read_text(encoding="utf-8"), re.M)}
        keys = self.texts((self.STATIC / "app.js").read_text(encoding="utf-8"))
        self.assertGreater(len(keys), 500)
        self.assertEqual(sorted(keys - set(lv)), [])
        for k in keys:  # a value the English text does not have would show as "undefined"
            self.assertLessEqual(set(re.findall(r"\{(\d+)", lv[k])), set(re.findall(r"\{(\d+)", k)), k)


class PartiesAndFacts(unittest.TestCase):
    def setUp(self):
        import sqlite3
        import tempfile
        from unittest import mock

        from saeimaread import db, facts, llm, parties
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.executescript(db.SCHEMA)
        self.con.execute("ALTER TABLE speeches ADD COLUMN bill TEXT")  # added when the bills are linked
        self.q = lambda sql, *a: [dict(r) for r in self.con.execute(sql, a)]
        ins = lambda t, **v: self.con.execute(f"INSERT INTO {t} ({','.join(chr(34) + k + chr(34) for k in v)}) VALUES ({','.join('?' * len(v))})", list(v.values()))
        for p, f, st in (("a", "NA", "current"), ("b", "NA", "previous"), ("c", "PRO", "current"), ("d", "PRO", "current")):
            ins("deputies", person=p, term=15, name=p.upper() + " Ābols", faction=f, status=st, new=0)
        ins("sittings", id="x", term=15, date="2026-12-01")
        for i, p, f, bill, w in (("s1", "a", "NA", "1/Lp15", 100), ("s2", "c", "PRO", "1/Lp15", 300), ("s3", "c", "PRO", "2/Lp15", 100)):
            ins("speeches", id=i, sitting_id="x", term=15, date="2026-12-01", kind="member", role="debate", person=p, speaker=p, faction=f, bill=bill, words=w, topic="tax", agenda="t")
        ins("bills", term=15, bill="1/Lp15", title="T", kind="bill", submitter="Deputāti C Ābols, D Ābols, A Ābols", last_date="2026-12-01",
            events='[{"date": "2026-12-01", "result": "par 60, pret 30, atturas 0 Pieņemts"}]')
        ins("votes", nr=1, term=15, time="2026-12-01T10:00", motive="Uzticības izteikšana Ministru kabinetam", par=1, pret=2, atturas=0)
        ins("party_votes", nr=1, faction="NA", par=1, pret=0, atturas=0, other=0, majority="Par")
        ins("party_votes", nr=1, faction="PRO", par=0, pret=2, atturas=0, other=0, majority="Pret")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(self.con.close)
        self.store = Path(tmp.name)
        for m in (mock.patch.object(llm, "STORE", self.store), mock.patch.object(facts, "_cache", {}), mock.patch.object(parties, "_cache", {})):
            m.start()
            self.addCleanup(m.stop)

    def answer(self, bill, name, model, speeches):
        import json
        d = self.store / "bill" / f"15-{bill.replace('/', '_')}"
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(json.dumps({"format": "x", "kind": "bill", "term": 15, "bill": bill, "model": model, "sources": [{"id": "S1", "url": "https://e.lv", "title": "t"}],
            "speeches": [{"id": i, "claims": [{"claim": f"{model} {v}", "verdict": v, "explanation": "", "sources": ["S1"]} for v in vs]} for i, vs in speeches.items()]}), encoding="utf-8")

    def test_research_feed(self):
        import json

        from saeimaread import research
        self.answer("1/Lp15", "20261201T100000.json", "Old", {"s1": ["false"]})
        self.answer("1/Lp15", "20261203T100000.json", "New", {"s1": ["supported", "disputed"]})
        self.answer("9/Lp15", "20261202T100000.json", "Gone", {})  # no longer in the database
        d = self.store / "promises" / "15-na"
        d.mkdir(parents=True)
        (d / "20261204T100000.json").write_text(json.dumps({"kind": "promises", "_key": "15-na", "term": 15, "party": "NA", "model": "M", "promises": [{"id": "1", "status": "kept"}, {"id": "2", "status": "kept"}]}), encoding="utf-8")
        for f in self.store.glob("bill/*/*.json"):
            f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "_key": f.parent.name, "_imported": f.stem}), encoding="utf-8")
        got = research.feed(self.q)
        # one entry per subject, by its newest answer, the older ones inside it
        self.assertEqual([(e["kind"], e["model"], len(e["earlier"])) for e in got], [("promises", "M", 0), ("bill", "New", 1), ("bill", "Gone", 0)])
        self.assertEqual(got[0]["status"], {"kept": 2})
        self.assertEqual((got[1]["title"], got[1]["topic"], got[1]["claims"]["n"], got[1]["claims"]["false"], got[1]["earlier"][0]["model"]), ("T", "tax", 2, 0, "Old"))
        self.assertIsNone(got[2]["title"])

    def test_bills_in_lists_say_how_many_ais_analysed_them(self):
        from app import server
        self.answer("1/Lp15", "20261201T100000.json", "One", {})
        self.answer("1/Lp15", "20261202T100000.json", "One", {})  # the same AI again
        self.answer("1/Lp15", "20261203T100000.json", "Two", {})
        rows = [{"bill": "1/Lp15"}, {"bill": "2/Lp15"}, {"bill": None}, {"bill": "1/Lp15", "term": 14}]
        self.assertEqual([r["llm"] for r in server._ai_answers(rows, 15)], [2, 0, 0, 0])

    def test_claims_are_counted_once(self):
        from saeimaread import facts
        self.answer("1/Lp15", "1.json", "Old", {"s1": ["false"], "s2": ["false"]})
        self.answer("1/Lp15", "2.json", "New", {"s1": ["supported"], "s2": ["supported", "disputed"], "s3": ["false"], "gone": ["false"]})
        self.answer("2/Lp15", "1.json", "New", {"s3": ["unverifiable"]})
        got = facts.checked(15, self.q)
        # the newest answer of a bill counts; a speech two bills' answers hold counts in the answer on its own bill
        self.assertEqual(sorted((c["speech"], c["verdict"]) for c in got["claims"]), [("s1", "supported"), ("s2", "disputed"), ("s2", "supported"), ("s3", "unverifiable")])
        c = facts.of(15, self.q, "person", "c")
        self.assertEqual((c["counts"]["n"], c["counts"]["supported"], c["counts"]["false"], c["read"], c["speeches"]), (3, 1, 0, 2, 2))
        self.assertEqual(facts.of(15, self.q, "faction", "NA")["counts"]["n"], 1)
        self.answer("2/Lp15", "3.json", "Newer", {"s3": ["false"]})  # a new answer shows without a restart
        self.assertEqual(facts.by_person(15, self.q)["c"]["false"], 1)

    def test_party_figures(self):
        from saeimaread import parties
        o = parties.overview(15, self.q)
        by = {p["faction"]: p for p in o["parties"]}
        self.assertEqual((by["NA"]["seats"], by["PRO"]["seats"]), (1, 2))  # who left does not hold a seat
        self.assertEqual(parties.with_page(self.q)[15], set(by))  # links to a party go only where it has a page
        self.assertEqual((by["PRO"]["word_share"], by["PRO"]["spoke"], by["PRO"]["members"]), (0.8, 1, 2))
        self.assertEqual((by["PRO"]["bills"], by["NA"]["bills"], by["NA"]["cosigned"]), (1, 0, 1))
        self.assertEqual(by["PRO"]["confidence"]["pret"], 2)
        d = parties.detail(15, "PRO", self.q)
        self.assertEqual([m["person"] for m in d["silent"]], ["d"])
        self.assertEqual((d["agree"][0]["faction"], d["agree"][0]["agree"]), ("NA", 0))
        self.assertIsNone(parties.detail(15, "ZZS", self.q))

    def test_outcome(self):
        from saeimaread.outcomes import bill_state
        from saeimaread.parties import outcome

        def now(kind, *steps):
            s = bill_state(kind, [{"date": f"2026-01-{i + 1:02}", "stage": stage, "result": r} for i, (stage, r) in enumerate(steps)])
            return s["state"], s["reading"], outcome(s["state"])
        sent, first = ("1", "Nod. kom."), ("2", "par 60, pret 30, atturas 0 Pieņemts")
        self.assertEqual(now("bill", sent), ("committee", None, "open"))
        self.assertEqual(now("bill", sent, first), ("passed", 1, "open"))
        self.assertEqual(now("bill", sent, first, ("3", "Izslēgts no DK")), ("passed", 1, "open"))  # postponed: as far as before
        self.assertEqual(now("bill", ("2", "par 91, pret 0, atturas 0 Nod. kom.")), ("passed", 1, "open"))  # adopted, then to the committee
        self.assertEqual(now("bill", sent, first, ("3", "par 60, pret 30, atturas 0 Likums")), ("law", None, "passed"))
        self.assertEqual(now("bill", sent, first, ("4", "par 60, pret 30, atturas 0 Likums"), ("5", "Nod. kom.")), ("returned", None, "open"))
        self.assertEqual(now("bill", ("1", "par 20, pret 60 Noraidīts")), ("rejected", 0, "rejected"))
        self.assertEqual(now("bill", sent, ("2", "par 20, pret 60 Noraidīts")), ("rejected", 1, "rejected"))
        self.assertEqual(now("bill", (None, "par 60, pret 30, atturas 0 Pieņemts")), ("passed", None, "open"))  # a database built before stages were kept
        self.assertEqual(now("draft decision", ("9", "par 80, pret 0, atturas 0 Paziņojums")), ("adopted", None, "passed"))
        self.assertEqual(now("request", ("9", "Nodots Pieprasījumu komisijai"), ("7", "par 30, pret 60, atturas 0 Noraidīts")), ("rejected", None, "rejected"))
        self.assertEqual(now("request", ("7", None)), ("none", None, "open"))

    def test_kind_of_vote(self):
        from saeimaread.outcomes import vote_kind
        for motive, want in (("Grozījumi Krimināllikumā (1289/Lp13), 1.lasījums", ("reading", 1)),
                             ("Par valsts budžetu 2025. gadam (757/Lp14), 2.lasījums, steidzams", ("reading", 2)),
                             ("Par priekšlikumu Nr.3. Grozījumi Valsts civildienesta likumā (1320/Lp13), 3.lasījums", ("proposal", 3)),
                             ("33. priekšlikums. Grozījumi Likumā par ostām (1045/Lp13), 3.lasījums", ("proposal", 3)),
                             ("Par likumprojekta atzīšanu par steidzamu. Grozījums Muzeju likumā (1578/Lp14), 1.lasījums", ("procedure", None)),
                             ("Grozījumi Augstskolu likumā (981/Lp13), nodošana komisijām", ("referral", None)),
                             ("Par likumprojekta Grozījumi Augstskolu likumā (619/Lp14), nodošana komisijām iekļaušanu Saeimas sēdes darba kārtībā", ("procedure", None)),
                             ("Grozījumi Civilstāvokļa aktu reģistrācijas likumā (1459/Lp14), 1.lasījums", ("reading", 1)),
                             ("Grozījumi likumā (56/Lp14), otrreizēja caurlūkošana", ("reading", None)),
                             ("Par Satversmes tiesas tiesneša apstiprināšanu (746/Lm13)", ("decision", None)), (None, ("decision", None))):
            self.assertEqual(vote_kind(motive), want, motive)

    def test_results_carry_the_day_of_the_vote(self):
        """The sitting of 10 December 2026 was finished on the 17th; its agenda stays dated the 10th."""
        import sqlite3

        from saeimaread import db
        con = sqlite3.connect(":memory:")
        con.executescript(db.SCHEMA)
        for i, (motive, day) in enumerate((("Likums (1/Lp15), 1.lasījums", "2026-12-17"), ("Par priekšlikumu Nr.1. Likums (1/Lp15), 1.lasījums", "2026-12-10"), ("Likums (2/Lp15), 1.lasījums", "2027-03-01"))):
            con.execute("INSERT INTO votes(id,term,time,motive,doc_nr,par,pret,atturas) VALUES(?,15,?,?,?,80,3,0)", (str(i), day + "T10:00:00+02:00", motive, "2/Lp15" if i == 2 else "1/Lp15"))
        con.execute("INSERT INTO sittings(id, term, date) VALUES('s', 15, '2026-12-17')")
        con.execute("INSERT INTO votes(id,sitting_id,term,time,motive,doc_nr,par,pret,atturas) VALUES('n','s',15,'2026-12-18T00:13:40+02:00','Likums (3/Lp15), 2.lasījums','3/Lp15',88,0,0)")
        item = lambda bill, result: {"term": 15, "bill": bill, "date": "2026-12-10", "result": result}
        got = db.vote_days(con, [item("1/Lp15", "par 80, pret 3, atturas 0 Pieņemts"), item("1/Lp15", "Nod. kom."), item("2/Lp15", "par 80, pret 3, atturas 0 Pieņemts"),
                                 item("3/Lp15", "par 88, pret 0, atturas 0 Likums")])
        self.assertEqual([x["date"] for x in got], ["2026-12-17", "2026-12-10", "2026-12-10", "2026-12-17"])  # the last one was after midnight


class Server(unittest.TestCase):
    def test_bills_sort_keys(self):
        from app import server
        words = ["Šķiroties", "“Čaka iela”", "Ceļš", "Sēde", "Āda", "Zeme", "Adata"]
        self.assertEqual(sorted(words, key=server._lv_key), ["Āda", "Adata", "Ceļš", "“Čaka iela”", "Sēde", "Šķiroties", "Zeme"])
        self.assertEqual(server._margin("par 74, pret 10, atturas 3 Likums"), 61)
        self.assertEqual(server._margin("par 20, pret 60"), -40)
        self.assertIsNone(server._margin("Izskatīts"))
        num = server.BILL_SORT["number"]
        self.assertEqual(sorted(["100/Lp14", "9/Lp14", "9/Lm14"], key=lambda b: num({"bill": b})), ["9/Lm14", "9/Lp14", "100/Lp14"])

    def test_only_local_host_names_are_answered(self):
        # a foreign domain pointed at 127.0.0.1 (DNS rebinding) must not reach the API
        from app import server
        opts = [m.kwargs for m in server.app.user_middleware if m.cls.__name__ == "TrustedHostMiddleware"]
        self.assertTrue(opts and "*" not in opts[0]["allowed_hosts"] and "localhost" in opts[0]["allowed_hosts"])

    def test_odd_addresses_are_refused(self):
        from fastapi import HTTPException

        from app import server
        from saeimaread import llm
        self.assertEqual([server._one_term(t) for t in ("14", " 15 ", "", None, "all", "²", "9" * 30)], [14, 15, None, None, None, None, None])
        # a question's key and a bill's number become names of files and folders
        for key in ("../bill/15-19_Lp15", "..", "a/b", "", "a" * 3000):
            self.assertEqual(llm.answers("archive", key), [], key[:20])
        for bill in ("../../x/Lp15", "1/Lp15/..", "Lp15", ""):
            with self.assertRaises(HTTPException):
                server.api_bill_context(15, bill)

    def test_one_sitting_day(self):
        import sqlite3
        from unittest import mock

        from app import server
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        self.addCleanup(con.close)
        con.executescript("""CREATE TABLE speeches(sitting_id, term, date, kind, role, person, bill, agenda, topic, words);
            CREATE TABLE sittings(id, term, date, title, transcript, error); CREATE TABLE bills(term, bill, title, kind, speeches, events);
            CREATE TABLE word_counts(sitting_id, term, stem, form, n); CREATE TABLE word_totals(term, stem, n);
            INSERT INTO bills VALUES (15, '1/Lp15', 'x', 'bill', 2, '[{"date": "2026-11-26", "result": "Nod. kom.", "stage": "1"}, {"date": "2026-12-03", "result": "par 60, pret 30, atturas 0 Pieņemts", "stage": "2"}, {"date": "2026-12-10", "result": "par 60, pret 30, atturas 0 Likums", "stage": "3"}]'),
              (15, '2/Lp15', 'y', 'bill', 0, '[{"date": "2026-11-26", "result": "Nod. kom.", "stage": "1"}, {"date": "2026-12-03", "result": "Izslēgts no DK", "stage": "2"}]');
            INSERT INTO sittings VALUES ('a', 15, '2026-12-03', 'A', '', NULL), ('b', 15, '2026-12-03', 'B', '', NULL), ('c', 15, '2026-12-10', 'C', '', NULL);
            INSERT INTO speeches VALUES ('a', 15, '2026-12-03', 'member', 'debate', 'p', '1/Lp15', 'x', 'tax', 30), ('b', 15, '2026-12-03', 'member', 'debate', 'r', '1/Lp15', 'x', 'budget', 50),
              ('b', 15, '2026-12-03', 'member', 'debate', 'r', NULL, 'y', 'tax', 20), ('c', 15, '2026-12-10', 'member', 'debate', 'p', '9/Lp15', 'z', 'tax', 10);
            INSERT INTO word_counts VALUES ('a', 15, 'nodokl', 'nodokļi', 9), ('b', 15, 'nodokl', 'nodoklis', 9), ('c', 15, 'skol', 'skola', 5);
            INSERT INTO word_totals VALUES (15, 'nodokl', 18), (15, 'skol', 5)""")
        with mock.patch.object(server, "q", lambda sql, *a: [dict(r) for r in con.execute(sql, a)]):
            last, day = server.api_sitting_day(15, ""), server.api_sitting_day(15, "2026-12-05")
            before, none = server.api_sitting_day(15, "2020-01-01"), server.api_sitting_day(14, "")
        self.assertEqual((last["day"], last["days"], last["items"][0]["page"]), ("2026-12-10", ["2026-12-10", "2026-12-03"], False))
        # both sittings of the day, one row per bill with the topic most of its words are about
        self.assertEqual((day["day"], day["speeches"], day["speakers"], day["words_total"], [s["id"] for s in day["sittings"]]), ("2026-12-03", 3, 2, 100, ["a", "b"]))
        self.assertEqual([(i["bill"], i["topic"], i["n"], i["w"], i["page"]) for i in day["items"]], [("1/Lp15", "budget", 2, 80, True), (None, "tax", 1, 20, False)])
        self.assertEqual(day["topics"], [{"topic": "budget", "share": .5, "usual": 0}, {"topic": "tax", "share": .5, "usual": 1}])
        self.assertEqual([(w["stem"], w["recent"], w["before"]) for w in day["words"]], [("nodokl", 18, 0)])
        self.assertEqual((before["day"], none["day"]), ("2026-12-03", None))
        # the state each day left a bill in, not today's; taken off the agenda decides nothing
        self.assertEqual([[(b["bill"], b["now"]["state"], b["now"]["reading"]) for b in d["decided"]] for d in (day, last)], [[("1/Lp15", "passed", 1)], [("1/Lp15", "law", None)]])

    def test_vote_list(self):
        import sqlite3
        from unittest import mock

        from app import server
        from saeimaread import db
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        self.addCleanup(con.close)
        con.executescript(db.SCHEMA)
        people = {"a": "NA", "b": "NA", "c": "NA", "x": "JV"}
        # c is missing on two voting days (absent), a leaves for good after the third
        for i, (motive, casts) in enumerate((("Likums par mežu (1/Lp15), 1.lasījums", {"a": "Pret", "b": "Par", "c": "Par", "x": "Par"}), ("Par priekšlikumu Nr.2. Likums par mežu (1/Lp15), 2.lasījums", {"a": "Nebalsoja", "b": "Par", "x": "Pret"}),
                                             ("Likums par mežu (1/Lp15), 2.lasījums, steidzams", {"a": "Par", "b": "Pret", "x": "Pret"}), ("Par tiesnesi (5/Lm15)", {"b": "Par", "c": "Par", "x": "Atturas"}))):
            n = lambda k: sum(v == k for v in casts.values())
            con.execute("INSERT INTO votes VALUES(?,?,?,15,?,?,?,?,?,?,?)", (i + 1, f"v{i}", "s", f"2026-12-0{i + 1}T10:00:00+02:00", motive, "5/Lm15" if i == 3 else "1/Lp15", n("Par"), n("Pret"), n("Atturas"), n("Nebalsoja")))
            con.executemany("INSERT INTO vote_casts VALUES(?,?,?,?)", [(i + 1, p, people[p], v) for p, v in casts.items()])
            con.execute("INSERT INTO party_votes VALUES(?, 'NA', 0, 0, 0, 0, ?)", (i + 1, "Pret" if i == 2 else "Par"))
        con.execute("INSERT INTO votes VALUES(9,'r','s',15,'2026-12-04T09:00:00+02:00','Deputātu klātbūtnes reģistrācija',NULL,0,0,0,0)")
        con.execute("INSERT INTO bills(term, bill) VALUES(15, '1/Lp15')")
        with mock.patch.object(server, "q", lambda sql, *a: [dict(r) for r in con.execute(sql, a)]):
            get = lambda **k: server.api_vote_list(**{"term": 15, "text": "", "kind": "all", "year": "", "result": "", "person": "", "cast": "", "sort": "date", "desc": True, "limit": 50} | k)
            nrs = lambda **k: [r["nr"] for r in get(**k)["rows"]]
            self.assertEqual(nrs(), [4, 3, 2, 1])  # newest first, without the attendance check
            self.assertEqual((nrs(kind="main"), nrs(kind="proposal"), nrs(text="mezu"), nrs(text="5/lm15"), nrs(year="2025")), ([4, 3, 1], [2], [3, 2, 1], [4], []))
            self.assertEqual((nrs(result="passed"), nrs(result="failed"), nrs(sort="result", limit=1)), ([4, 1], [3, 2], [1]))
            self.assertEqual([r["bill"] for r in get()["rows"]], [None, "1/Lp15", "1/Lp15", "1/Lp15"])  # a link only where there is a page
            self.assertEqual([(r["nr"], r["cast"], r["rebel"]) for r in get(person="a")["rows"]], [(3, "Par", True), (2, "none", False), (1, "Pret", True)])
            self.assertEqual([r["cast"] for r in get(person="c")["rows"]], ["Par", "absent", "absent", "Par"])
            self.assertEqual((nrs(person="a", cast="rebel"), nrs(person="c", cast="absent"), dict(get(person="c")["casts"]), get(person="a")["rebels"]), ([3, 1], [3, 2], {"Par": 2, "absent": 2}, 2))
            self.assertEqual(nrs(person="nobody"), [])

    def test_malformed_requests_are_refused(self):
        from fastapi.testclient import TestClient

        from app import server
        c = TestClient(server.app, base_url="http://localhost", headers={"X-SaeimaRead": "1"})
        for url in ("/api/claude/choice", "/api/claude/engine", "/api/claude/estimate", "/api/claude/key"):
            for body in (b"", b"[]", b"5", b"{x", b"null", b"\xff\xfe"):
                self.assertEqual(c.post(url, content=body).status_code, 400, (url, body))
        self.assertEqual(c.post("/api/claude/engine", content=b'{"engine": [1]}').status_code, 422)
        self.assertEqual(c.post("/api/claude/estimate", content=b'{"kind": "bill", "term": 1e400, "bill": "1/Lp15"}').status_code, 400)

    def test_every_data_table_can_be_sorted(self):
        # tables that are a grid or a list of different figures, where an order of rows means nothing
        fixed = {'<table class="cmpt">', '<table class="cmpt matrix">', '<table class="who">'}
        js = (Path(__file__).parent.parent / "app" / "static" / "app.js").read_text(encoding="utf-8")
        tables = [m for m in re.findall(r"<table[^>]*>(?=<thead>|\$\{subHead\})", js) if "data-sort" not in m and m not in fixed]
        # the bills and the list of votes are sorted by the server; the other is the party × party grid of the Votes tab
        self.assertEqual(sorted(tables), ['<table class="heat">', '<table class="stack">', '<table class="votes">'])

    def test_interrupted_update_is_reported(self):
        import tempfile
        from unittest import mock

        from app import server
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "UPDATE_MARK", Path(d) / "update-running"), \
                mock.patch.object(server, "meta", return_value=None), mock.patch.object(server.lock, "PATH", Path(d) / "update.lock"):
            self.assertEqual(server.update_status()["state"], "idle")
            server.UPDATE_MARK.write_text("2026-12-17T15:38:21+00:00", encoding="utf-8")
            self.assertEqual(server.update_status()["state"], "interrupted")
            with server.lock.hold():  # an update started by launch.cmd
                self.assertEqual(server.update_status()["state"], "elsewhere")


class SafeUpdates(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest import mock

        from saeimaread import common
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for m in (mock.patch.object(common, "MIN_INTERVAL_S", 0), mock.patch.object(common, "RETRY_AFTER", (0, 0)),
                  mock.patch.object(common, "PATIENT", True), mock.patch.object(common, "_failures", {})):
            m.start()
            self.addCleanup(m.stop)

    def site(self, *answers):
        """A web site that gives these answers in turn: bytes, a status, or no answer at all (None)."""
        from unittest import mock

        import requests

        from saeimaread import common
        left = list(answers)

        def get(url, timeout):
            a = left.pop(0)
            if a is None:
                raise requests.ConnectionError("down")
            r = requests.Response()
            r.status_code, r._content = (a, b"") if isinstance(a, int) else (200, a)
            return r

        m = mock.patch.object(common, "_session", return_value=mock.Mock(get=mock.Mock(side_effect=get)))
        m.start()
        self.addCleanup(m.stop)
        return left

    def test_a_download_is_tried_again(self):
        from saeimaread import common
        self.site(None, 503, b"page")
        self.assertEqual(common.fetch("https://x.lv/a", self.dir / "a"), b"page")

    def test_the_saved_copy_stands_in(self):
        import requests

        from saeimaread import common
        (self.dir / "a").write_bytes(b"old")
        left = self.site(None, None, None, 404, b"new")
        self.assertEqual(common.fetch("https://x.lv/a", self.dir / "a", refresh=True), b"old")
        with self.assertRaises(requests.HTTPError):  # nothing saved; "not found" is not asked again
            common.fetch("https://x.lv/b", self.dir / "b")
        self.assertEqual(left, [b"new"])
        self.assertEqual(common.fetch("https://x.lv/a", self.dir / "a", refresh=True), b"new")

    def test_a_site_that_is_down_is_not_asked_three_times_for_every_page(self):
        import requests

        from saeimaread import common
        left = self.site(*[None] * 20)
        for i in range(5):
            with self.assertRaises(requests.ConnectionError):
                common.fetch(f"https://x.lv/{i}", self.dir / str(i))
        self.assertEqual(20 - len(left), 3 * 3 + 2)

    def test_an_update_without_a_connection_does_not_end_well(self):
        from unittest import mock

        import requests

        from saeimaread import crawl
        (self.dir / "index").mkdir()
        for name in ("15-sedes.html", "14-stenogrammas.html"):
            (self.dir / "index" / name).write_text("saved")
        self.site(*[None] * 9)
        with mock.patch.object(crawl, "RAW", self.dir):
            for find in (lambda: crawl.discover_15(None), lambda: crawl.discover_edited(14, None)):
                with self.assertRaises(requests.ConnectionError):
                    find()

    def test_an_unusable_page_does_not_replace_the_good_copy(self):
        import json
        from unittest import mock

        from saeimaread import crawl, parse
        page, text = b'<h1>2026. gada 17. decembris</h1><a data-lt-src="/x.json">', json.dumps({"parts": [{"start": "2026-12-17T09:00"}]}).encode()
        sitting = {"term": 15, "transcript": "https://www.saeima.lv/lv/a/", "source": "unedited"}
        card = '<li data-name="x" data-vards="A" data-uzvards="B{}"><a class="dep-card__name" href="/d/{}/"></li>'
        with mock.patch.object(crawl, "RAW", self.dir), mock.patch.object(crawl, "ROOT", self.dir), mock.patch.object(parse, "RAW", self.dir):
            self.site(page, text, b"<h1>Under repair</h1>", page, b"<html>not JSON", page, b'{"parts": []}')
            crawl.fetch_transcript(dict(sitting))
            for _ in range(3):
                with self.assertRaises(Exception):
                    crawl.fetch_transcript(dict(sitting))
                self.assertEqual(crawl.transcript_path(sitting).read_bytes(), text)
                self.assertEqual((self.dir / "transcripts" / "pages" / "a.html").read_bytes(), page)
            good = "".join(card.format(i, i) for i in range(20)).encode()
            (self.dir / "deputies_15.html").write_bytes(good)
            with mock.patch.object(crawl, "fetch", side_effect=lambda url, dest, **kw: dest.write_bytes(b"\xff\xfe") if "sasaukumi" in url else b""):
                self.assertEqual(len(crawl.fetch_deputies([15])), 20)
                self.assertEqual((self.dir / "deputies_15.html").read_bytes(), good)
                (self.dir / "deputies_15.html").unlink()
                with self.assertRaises(crawl.PageChanged):  # the first download is already bad
                    crawl.fetch_deputies([15])
            self.assertFalse((self.dir / "deputies_15.html").exists())

    def test_a_new_sitting_whose_page_fails_does_not_stop_the_others(self):
        from unittest import mock

        from saeimaread import crawl
        at = "/lv/sasaukumi/15-saeima/saeimas-sedes/"

        def fetch(url, dest, **kw):
            if url.endswith("/b/"):
                raise OSError("down")
            return "".join(f'<a href="{at}{x}/">' for x in "abc").encode() if url.endswith(at) else b"<h1>Sede</h1>"
        with mock.patch.object(crawl, "fetch", fetch):
            self.assertEqual([s["sitting_page"][-2] for s in crawl.discover_15(None)], ["a", "c"])

    def test_known_sittings_are_not_lost(self):
        from saeimaread.crawl import PageChanged, keep_known
        s = lambda i, t=15: {"id": f"{t}-{i}", "term": t, "transcript": f"t{t}-{i}", "sitting_page": f"p{i}" if t == 15 else None}  # noqa: E731
        old = [s(i) for i in range(13)] + [s(i, 14) for i in range(200)]
        with self.assertRaises(PageChanged):  # the page changed: not one sitting found
            keep_known([], old, [15])
        self.assertEqual(keep_known([], old, [15], force=True), [])
        new = [s(i) for i in range(12)] + [s(20)]  # one download failed, one sitting is new
        self.assertEqual({x["id"] for x in keep_known(new, old, [15])}, {f"15-{i}" for i in (*range(13), 20)})
        edited = [{**s(i), "transcript": f"edited{i}"} for i in range(13)]  # the same sittings, their edited transcripts
        self.assertEqual(len(keep_known(edited, old, [15])), 13)
        self.assertEqual(len(keep_known([s(i, 14) for i in range(190)], old, [14])), 200)

    def test_one_missing_vote_page_costs_one_vote(self):
        from unittest import mock

        from saeimaread import crawl
        unid = [f"{i:032X}" for i in range(3)]
        agenda = "".join(f'addVotesLink("{"A" * 32}","{u}")' for u in unid).encode()

        def fetch(url, dest, refresh=False):
            if unid[1] in url:
                raise OSError("down")
            return agenda
        (self.dir / "raw").mkdir()
        s = {"term": 15, "agenda_nr": "n", "date": "2026-12-01"}
        with mock.patch.object(crawl, "fetch", fetch), mock.patch.object(crawl, "RAW", self.dir / "raw"), mock.patch.object(crawl, "ROOT", self.dir):
            crawl.fetch_votes(s)
        self.assertEqual((s["vote_records"], s["votes_dir"]), (3, "raw/votes/15/n"))
        self.assertIn("1 of 3", s["votes_error"])

    def test_two_updates_do_not_run_at_once(self):
        import os
        import time

        from saeimaread import lock
        path = self.dir / "update.lock"
        with lock.hold(path):
            self.assertTrue(lock.held(path))
            with self.assertRaises(lock.Busy), lock.hold(path):
                pass
            self.assertTrue(path.exists())  # the second one leaves the first one's lock alone
        self.assertFalse(path.exists())
        path.write_text("killed")
        os.utime(path, (time.time() - 600,) * 2)
        with lock.hold(path):  # left behind by an update that was killed
            self.assertTrue(lock.held(path))

    def test_a_much_smaller_database_is_not_taken(self):
        import sqlite3
        from unittest import mock

        from saeimaread import db

        def make(name, n):
            con = sqlite3.connect(self.dir / name)
            con.execute("CREATE TABLE speeches(term INT, sitting_id TEXT, kind TEXT)")
            con.executemany("INSERT INTO speeches VALUES(15, ?, 'member')", [(f"s{i // 5}",) for i in range(n)])
            con.commit()
            con.close()
            return self.dir / name
        old = make("saeima.db", 100)
        self.assertEqual(db.shrunk(old, make("a", 98)), [])
        self.assertIn("2 sittings and 10 speeches, 20 and 100 before", db.shrunk(old, make("b", 10))[0])
        self.assertEqual(db.shrunk(self.dir / "none", old), [])
        with mock.patch.object(db, "DB", old), mock.patch.object(db, "PREVIOUS", self.dir / "saeima.previous.db"):
            db.swap_in(self.dir / "a")
            size = lambda p: sqlite3.connect(p).execute("SELECT COUNT(*) FROM speeches").fetchone()[0]  # noqa: E731
            self.assertEqual((size(old), size(db.PREVIOUS)), (98, 100))

    def test_one_step_back_and_forward_keeps_the_ai_answers(self):
        import json
        import sqlite3
        from unittest import mock

        from saeimaread import db, llm
        day = "15-2026-12-17-reg"

        def make(name, texts):
            con = sqlite3.connect(self.dir / name)
            con.execute("CREATE TABLE sittings(id TEXT, term INT, date TEXT)")
            con.execute("INSERT INTO sittings VALUES('s', 15, '2026-12-17')")
            con.execute("CREATE TABLE speeches(id TEXT, sitting_id TEXT, term INT, date TEXT, speaker TEXT, text TEXT, words INT)")
            con.executemany("INSERT INTO speeches VALUES(?, 's', 15, '2026-12-17', 'A', ?, ?)", [(f"{day}-{n}", t, len(t.split())) for n, t in texts.items()])
            con.commit()
            con.close()
        old, moved, new = ("Šis ir pirmais teikums par budžetu un nodokļiem valstī", "Cits runātājs te saka pavisam ko citu par skolām laukos",
                           "Tikai jaunajā sēdē teikts par lidostu un aviokompāniju nākotni")
        make("saeima.previous.db", {"0001": old, "0002": moved})
        make("saeima.db", {"0001": old, "0003": moved, "0004": new})
        answer = self.dir / "e" / "bill" / "k" / "a.json"
        answer.parent.mkdir(parents=True)
        cites = [f"{day}-{n}" for n in ("0001", "0003", "0004")]
        answer.write_text(json.dumps(cites))
        with mock.patch.object(db, "DB", self.dir / "saeima.db"), mock.patch.object(db, "PREVIOUS", self.dir / "saeima.previous.db"), \
                mock.patch.object(llm, "STORE", self.dir / "e"):
            db.back()
            self.assertEqual(json.loads(answer.read_text()), [f"{day}-0001", f"{day}-0002", f"{day}-0004-away"])
            db.back()
            self.assertEqual(json.loads(answer.read_text()), cites)
            with mock.patch.object(db.os, "link", side_effect=OSError("no links here")):
                db.back()  # the same on a disk without a second name for a file
            self.assertTrue(db.DB.exists() and db.PREVIOUS.exists())
            # the update after a step back finds the speech again under its new number
            from saeimaread import relink
            make("next.db", {"0001": old, "0002": moved, "0007": new})
            self.assertEqual(relink.moves(db.DB, self.dir / "next.db", llm.STORE, aside=db.PREVIOUS), {f"{day}-0004-away": f"{day}-0007"})
            with mock.patch.object(db.os, "replace", side_effect=[None, PermissionError("open"), None]) as calls:
                with self.assertRaises(PermissionError):
                    db.back()
            self.assertEqual(calls.call_args_list[-1].args[1], db.PREVIOUS)  # the earlier database keeps its name

    def test_a_memo_is_not_replaced_by_the_bill_text_when_a_page_fails(self):
        import json
        from unittest import mock

        from saeimaread import context
        (self.dir / "memo.json").write_text(json.dumps({"text": "Anotācija", "kind": "memo"}), encoding="utf-8")
        docs = [{"label": "LP teksts: un anotācija", "url": "bad"}, {"label": "LP teksts", "url": "good"}]

        def fetch(url, dest, refresh=False):
            if url == "bad":
                raise OSError("down")
            return b"<a href='/x/$FILE/a.docx'>"
        with mock.patch.object(context, "bill_dir", return_value=self.dir), mock.patch.object(context, "fetch", fetch), \
                mock.patch.object(context, "_text_of_file", return_value="Likuma teksts " * 9):
            self.assertEqual(context.fetch_memo({"term": 15, "bill": "1/Lp15", "documents": docs}, refresh=True)["text"], "Anotācija")

    def test_a_memo_is_not_lost_when_titania_is_down(self):
        import json
        from unittest import mock

        from saeimaread import context
        (self.dir / "memo.json").write_text(json.dumps({"text": "Anotācija", "kind": "memo"}), encoding="utf-8")
        with mock.patch.object(context, "bill_dir", return_value=self.dir), mock.patch.object(context, "fetch", side_effect=OSError("down")):
            memo = context.fetch_memo({"term": 15, "bill": "1/Lp15", "documents": [{"label": "LP teksts: un anotācija", "url": "u"}]}, refresh=True)
        self.assertEqual(memo["text"], "Anotācija")


class Backup(LLMImport):
    """The stored answers as a zip file, and back."""

    def store_one(self, store):
        from unittest import mock

        from saeimaread import llm
        m = mock.patch.object(llm, "STORE", store)
        m.start()
        self.addCleanup(m.stop)
        data, warnings = self.answer()
        data["_source"], data["_effort"], data["_usage"] = "code", "high", {"cost": None, "plan": True, "models": ["m"], "input_tokens": 5}
        return llm.store(data, warnings, "x.json")

    def test_round_trip(self):
        import json
        import sqlite3

        from saeimaread import backup
        path = self.store_one(Path(self.dir.name) / "e")
        before, raw = json.loads(path.read_text(encoding="utf-8")), backup.pack()
        self.assertEqual(backup.restore(raw, self.db, []), {"added": 0, "here": 1, "refused": []})
        path.unlink()
        con = sqlite3.connect(self.db)
        con.execute("UPDATE speeches SET bill='23/Lp15'")  # what the answer read is now under another bill: nothing is lost
        con.commit()
        con.close()
        self.assertEqual(backup.restore(raw, self.db, [])["added"], 1)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), before)

    def test_an_answer_from_before_a_correction_finds_its_speeches(self):
        import json
        import sqlite3

        from saeimaread import backup
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE sittings(id TEXT, term INT, date TEXT)")
        con.execute("INSERT INTO sittings VALUES('x', 15, '2026-12-10')")
        con.execute("ALTER TABLE speeches ADD COLUMN sitting_id TEXT")
        day = "15-2026-12-10-reg"
        con.executemany("INSERT INTO speeches VALUES(?, 15, '22/Lp15', 'member', ?, 'x')", [
            (f"{day}-0001", "Paldies, sēdes vadītāj!"), (f"{day}-0002", "Kolēģi! Mēs šo likumprojektu noteikti atbalstīsim. Paldies.")])
        con.commit()
        con.close()
        quote = "Mēs šo likumprojektu noteikti atbalstīsim."
        text = lambda i, q: json.dumps({"speeches": [{"id": i, "quote": q, "quote_ok": True}], "summary": {"sources": [f"SPEECH:{i}"]}}, ensure_ascii=False)  # noqa: E731
        follow = lambda i, q: json.loads(backup._follow(text(i, q), self.db))["summary"]["sources"]  # noqa: E731
        self.assertEqual(follow(f"{day}-0002", quote), [f"SPEECH:{day}-0002"])
        self.assertEqual(follow(f"{day}-0001", quote), [f"SPEECH:{day}-0002"])      # the numbers moved by one
        self.assertEqual(follow(f"{day}-u-0044", quote), [f"SPEECH:{day}-0002"])    # the edited transcript has replaced this one
        self.assertEqual(follow(f"{day}-0001", "Šāda teikuma vairs nekur nav, un tas ir labi."), [f"SPEECH:{day}-0001-lost"])

    def test_foreign_files_stay_out(self):
        import io
        import json
        import zipfile

        from saeimaread import backup, llm
        path = self.store_one(Path(self.dir.name) / "e")
        good = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("../../evil.json", "{}")
            z.writestr("bill/15-22_Lp15/20260101T000000.json", "{broken")
            z.writestr("bill/15-22_Lp15/20260102T000000.json", json.dumps({**good, "bill": "99/Lp15"}))
            z.writestr("bill/15-23_Lp15/20260103T000000.json", json.dumps(good))  # stored under another bill
            z.writestr("bill/15-22_Lp15/20260104T000000.json", json.dumps({**good, "_usage": {"cost": "<b>", "seconds": 3}}))
            z.writestr("archive/15-22/20260105T000000.json", json.dumps({"kind": "archive", "_imported": "2026-01-01"}))
        got = backup.restore(out.getvalue(), self.db, [])
        self.assertEqual((got["added"], len(got["refused"])), (1, 5))
        kept = json.loads(next(llm.STORE.glob("*/*/*.json")).read_text(encoding="utf-8"))
        self.assertEqual(kept["_usage"], {"seconds": 3})
        for raw in (b"no zip", b""):
            with self.assertRaises(llm.ImportError_):
                backup.restore(raw, self.db, [])

    def test_archive_answer_comes_back(self):
        import json
        from unittest import mock

        from saeimaread import backup, llm
        data, warnings = Archive().check({"answered": "yes", "short": "S", "points": [{"text": "P", "quotes": [{"speech": "s1", "quote": "vajadzīga nacionālā aviokompānija"}]}]})
        with mock.patch.object(llm, "STORE", Path(self.dir.name) / "a"):
            path = llm.store({**data, "model": "m", "_source": "code"}, warnings, "x")
            before, raw = json.loads(path.read_text(encoding="utf-8")), backup.pack()
            path.unlink()
            self.assertEqual(backup.restore(raw, self.db, [])["added"], 1)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), before)


class LongDebates(unittest.TestCase):
    def test_short_speeches_leave_their_room_to_long_ones(self):
        from saeimaread.llm import shortened, word_cap
        self.assertIsNone(word_cap([10, 20], 30))
        self.assertEqual(word_cap([10, 100, 100], 110), 50)  # not 36, a third of the room each
        self.assertEqual(shortened([10, 100, 100], 110), {"words": 210, "sent": 110, "speeches": 2, "cap": 50})
        self.assertIsNone(shortened([]))
        lengths = [i % 700 for i in range(900)]
        self.assertGreater(shortened(lengths)["sent"], 59_000)

    def test_language_of_an_answer(self):
        from saeimaread.llm import language
        self.assertEqual(language({"summary": {"text": "Likumprojekts paredz samazināt iedzīvotāju ienākuma nodokli ģimenēm ar bērniem."}}), "lv")
        self.assertEqual(language({"summary": {"text": "Jūlija Stepaņenko and Ainārs Šlesers argued that the bill would lower the tax for families, while Nacionālā apvienība opposed it."}}), "en")
        self.assertEqual(language({}), "en")


class Find(unittest.TestCase):
    def test_suggestions(self):
        import sqlite3
        import tempfile
        from unittest import mock

        from app import server
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.db"
            con = sqlite3.connect(path)
            con.execute("CREATE TABLE deputies(person TEXT, name TEXT, term INT, faction TEXT)")
            con.executemany("INSERT INTO deputies VALUES(?,?,?,?)", [("julija stepanenko", "Jūlija Stepaņenko", 13, "SASKAŅA"), ("julija stepanenko", "Jūlija Stepaņenko", 15, "SV/AJ"), ("a b", "Regīna Ločmele-Luņova", 14, "X")])
            con.execute("CREATE TABLE bills(term INT, bill TEXT, title TEXT, speeches INT, last_date TEXT)")
            con.executemany("INSERT INTO bills VALUES(?,?,?,?,?)", [(15, "22/Lp15", "Grozījumi “Air Baltic Corporation AS” likumā", 5, "2026-12-01"),
                (14, "22/Lp14", "Par pensijām", 0, None), (15, "122/Lp15", "Par valsts pensiju", 2, "2026-12-02")])
            con.commit()
            con.close()
            with mock.patch.object(server, "DB", path), mock.patch.object(server, "_found", {"db": None}):
                find = lambda t: server.api_find(t, 15)  # noqa: E731
                self.assertEqual([(p["name"], p["terms"], p["faction"]) for p in find("stepanenko j")["people"]], [("Jūlija Stepaņenko", [13, 15], "SV/AJ")])
                self.assertEqual(len(find("lunova")["people"]), 1)
                self.assertEqual([b["bill"] for b in find("airbaltic")["bills"]], ["22/Lp15"])
                self.assertEqual([b["bill"] for b in find("22")["bills"]], ["22/Lp15", "22/Lp14"])
                self.assertEqual([b["bill"] for b in find("22/lp14")["bills"]], ["22/Lp14"])
                self.assertEqual([b["bill"] for b in find("pensijas")["bills"]], ["122/Lp15", "22/Lp14"])
                self.assertEqual(find("“”")["bills"], [])


class Speed(unittest.TestCase):
    def test_kept_answers_are_dropped_when_the_data_changes(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app import cache
        app, state = FastAPI(), {"sign": 1, "runs": 0}

        @app.get("/api/overview")
        def overview(term: int = 15):
            state["runs"] += 1
            return {"term": term, "runs": state["runs"], "word": "ķīļi"}

        @app.get("/api/claude")
        def claude():
            state["runs"] += 1
            return state["runs"]

        store = cache.install(app, lambda: state["sign"])
        c = TestClient(app)
        first = c.get("/api/overview?term=14")
        self.assertEqual(c.get("/api/overview?term=14").json(), first.json())
        self.assertEqual(c.get("/api/overview?term=13").json()["term"], 13)
        self.assertEqual(c.get("/api/overview?term=x").status_code, 422)  # an error is not kept
        self.assertEqual(len(store.kept), 2)
        state["sign"] = 2
        self.assertEqual(c.get("/api/overview?term=14").json()["runs"], 3)
        self.assertNotEqual(c.get("/api/claude").json(), c.get("/api/claude").json())  # live state is never kept

    def test_kept_answers_have_a_size_limit(self):
        from app.cache import Answers
        a = Answers(limit=100)
        a.get("x", 1)
        for i in range(10):
            a.put(str(i), 1, b"." * 20, "t")
        a.put("big", 1, b"." * 60, "t")
        self.assertEqual((a.size, list(a.kept)), (100, ["5", "6", "7", "8", "9"]))
        a.put("late", 0, b".", "t")  # worked out from the data before the change
        self.assertNotIn("late", a.kept)

    def test_foreign_host_gets_no_kept_answer(self):
        from fastapi.testclient import TestClient
        from app import server
        names = [m.cls.__name__ for m in server.app.user_middleware]  # the first one runs first
        kept = next(i for i, m in enumerate(server.app.user_middleware) if "answers" in str(m.kwargs.get("dispatch")))
        self.assertLess(names.index("TrustedHostMiddleware"), kept)
        self.assertEqual(TestClient(server.app, base_url="http://evil.example").get("/api/meta").status_code, 400)

    def test_database_is_copied_only_when_changed(self):
        import os
        import sqlite3
        import tempfile
        from saeimaread import db, live
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "a.db", Path(d) / "b.db"
            con = sqlite3.connect(src)
            con.executescript(db.SCHEMA)
            con.executemany("INSERT INTO word_counts VALUES(?,?,?,?,?)", [("s1", 14, "nodok", "nodoklis", 2), ("s2", 14, "nodok", "nodokļi", 3)])
            con.execute("INSERT INTO votes(nr, id, term, time, par, pret, atturas) VALUES(1, 'v', 14, '2024-01-02T10:00', 2, 1, 0)")
            con.executemany("INSERT INTO vote_casts VALUES(1,?,?,?)", [("a", "NA", "Par"), ("b", "NA", "Nebalsoja"), ("c", "IND", "Par")])
            con.executemany("INSERT INTO party_votes VALUES(1,?,1,0,0,0,?)", [("NA", "Par"), ("IND", None)])
            con.commit()
            con.close()
            self.assertTrue(live.copy(src, dst))
            con = sqlite3.connect(dst)
            self.assertEqual(con.execute("SELECT * FROM word_totals").fetchall(), [(14, "nodok", 5)])
            self.assertEqual(con.execute("SELECT * FROM line_votes").fetchall(), [(14, "2024", "a", 1)])
            self.assertFalse(live.tune(con))  # once is enough
            con.close()
            self.assertFalse(live.copy(src, dst))
            os.utime(src, ns=(1, 1))
            self.assertTrue(live.copy(src, dst))

    def test_meaning_index_finds_the_passage(self):
        import json
        import tempfile
        import numpy as np
        from saeimaread.embed import Index
        with tempfile.TemporaryDirectory() as d:
            v = np.zeros((3, 384), dtype=np.float16)
            v[0, 0], v[1, 1], v[2, 1] = 1, 1, 0.5
            np.save(Path(d) / "vectors.npy", v)
            (Path(d) / "passages.json").write_text(json.dumps({"model": "m", "passages": [["z", "h", 0, 5], ["b", "h", 7, 9], ["z", "h", 5, 8]]}), encoding="utf-8")
            i = Index(Path(d))
            self.assertEqual(i.search(v[1].astype(np.float32), k=2), [{"speech": "b", "start": 7, "end": 9, "score": 1.0}, {"speech": "z", "start": 5, "end": 8, "score": 0.5}])
            self.assertEqual([h["speech"] for h in i.search(v[1].astype(np.float32), allowed={"z"})], ["z"])

    def test_stored_answers_are_read_again_when_changed(self):
        import json
        import tempfile
        from unittest import mock
        from saeimaread import llm
        with tempfile.TemporaryDirectory() as d, mock.patch.object(llm, "STORE", Path(d)), mock.patch.dict(llm._seen, {"version": None}):
            before = llm.version()
            p = llm.store({"kind": "bill", "_key": "15-1_Lp15", "model": "A", "summary": {"text": "one"}}, [], "f")
            self.assertNotEqual(llm.version(), before)
            llm.answers("bill", "15-1_Lp15")[0]["model"] = "changed by a page"
            self.assertEqual(llm.answers("bill", "15-1_Lp15")[0]["model"], "A")
            p.write_text(json.dumps({"kind": "bill", "_key": "15-1_Lp15", "model": "Longer"}), encoding="utf-8")
            self.assertEqual(llm.answers("bill", "15-1_Lp15")[0]["model"], "Longer")
            llm.delete(p.relative_to(d).as_posix())
            self.assertEqual((llm.version(), llm.answers("bill", "15-1_Lp15")), ((), []))


if __name__ == "__main__":
    unittest.main()

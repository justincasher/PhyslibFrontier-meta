import unittest
from observatory import inventory, question_files, question_transitions, source_file


class ObservatoryTest(unittest.TestCase):
    def test_nested_comments_and_strings(self):
        text = '/- def false1 := 1 /- lemma false2 := 2 -/ -/\n-- theorem false3\nnoncomputable def real := "lemma fake"\nlemma x : True := trivial\nimport PhyslibFrontier.Basic\n'
        result = source_file(text)
        self.assertEqual(result["definitions"], 1)
        self.assertEqual(result["results"], 1)
        self.assertEqual(result["imports"], ["PhyslibFrontier.Basic"])

    def test_inventory_separates_question_evidence(self):
        paths = {
            "PhyslibFrontier/QM/Foo.lean": "def x := 1\nlemma y : True := trivial\n",
            "PhyslibFrontier/QM/Bar.lean": "import PhyslibFrontier.QM.Foo\n",
            "Questions/g1/Question.md": "", "Questions/g1/Evidence/Basic.md": "",
            "Questions/g1/Evidence/Challenge.lean": "lemma answer : True := sorry",
            "Questions/g1/Evidence/Solution.lean": "lemma answer : True := trivial",
            "Questions/g2/Question.md": "", "Questions/g2/Evidence/Basic.md": "",
            "Questions/g3/Question.md": "", "Questions/README.md": "",
            "Directions/lamb-shift.md": "",
            "Papers/2601.12345/_defaults.json": "{}",
            "Papers/2601.12345/links.jsonl": '{"relation":"exactMatch"}\n{"relation":"noMatch"}\n',
        }
        state = inventory(paths, paths.__getitem__)
        self.assertEqual(state["library"]["files"], 2)
        self.assertEqual(state["library"]["results"], 1)
        self.assertEqual(state["subjects"]["QM"]["definitions"], 1)
        self.assertEqual(state["most_imported"], {"PhyslibFrontier.QM.Foo": 1})
        self.assertEqual(state["science"], {"questions": 3, "solution_evidence": 1, "partial_evidence": 1,
                                             "no_evidence": 1, "complete_evidence": 1, "directions": 1, "papers": 1,
                                             "annotation_records": 2, "invalid_annotation_records_or_files": 0})

    def test_solution_file_and_literature_relations(self):
        paths = {"Questions/g/Question.md": "", "Questions/g/Evidence/Solution.lean": "",
                 "Papers/2601.12345/_defaults.json": "{}", "Papers/2601.12345/links.jsonl": '{"relation":"noMatch"}',
                 "Papers/2601.99999/links.jsonl": '{"relation":"exactMatch"}'}
        result = inventory(paths, paths.__getitem__)
        self.assertEqual(result["science"]["solution_evidence"], 1)
        self.assertEqual(result["science"]["complete_evidence"], 0)
        self.assertEqual(result["science"]["papers"], 1)
        self.assertEqual(result["literature_relations"], {"noMatch": 1})

    def test_question_transitions_and_left_censoring(self):
        snapshots = [(100, {"old"}, set()), (200, {"old", "new"}, {"old"}),
                     (300, {"old", "new"}, {"old", "new"})]
        result = question_transitions(snapshots, 150)
        self.assertEqual(result["observed_completion_seconds"], [100])
        self.assertEqual(result["completion_events_missing_creation"], 1)
        self.assertEqual(sum(x["new_solution_evidence"] for x in result["events"]), 2)
        self.assertEqual(question_files(["Questions/g/Question.md", "Questions/g/Evidence/Solution.lean"]), ({"g"}, {"g"}))

    def test_past_revisions_with_the_old_names_count_as_questions(self):
        # Before questions were called questions, they were Goals/<id>/Goal.md.
        self.assertEqual(question_files(["Goals/g/Goal.md", "Goals/g/Evidence/Solution.lean"]), ({"g"}, {"g"}))
        paths = {"Goals/g/Goal.md": "", "Goals/g/Evidence/Basic.md": ""}
        self.assertEqual(inventory(paths, paths.__getitem__)["science"]["questions"], 1)
        self.assertEqual(question_files(["Goals/g/Question.md", "Questions/g/Goal.md"]), (set(), set()))

    def test_invalid_paper_file(self):
        paths = {"Papers/2601.12345/_defaults.json": "{}", "Papers/2601.12345/links.jsonl": "not JSON"}
        result = inventory(paths, paths.__getitem__)
        self.assertEqual(result["science"]["invalid_annotation_records_or_files"], 1)
        self.assertEqual(result["science"]["annotation_records"], 0)


if __name__ == "__main__":
    unittest.main()

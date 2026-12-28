"""Older files are kept before the agent deletes or overwrites them, and come back byte for byte; ordinary work goes on without a word."""
import hashlib, os, signal, subprocess, sys, time, unittest, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_core
from test_core import py

START = "import os, shutil, json, glob, zipfile, tempfile, sqlite3, subprocess\nfrom pathlib import Path"


class Kept(unittest.TestCase):
    play, mono = test_core.Core.play, test_core.Core.mono

    def setUp(self):
        test_core.Core.setUp(self)
        warnings.simplefilter("ignore")  # a file that code leaves open is no matter here; the words would stand in the output
        self.home, self.agent = self.home.resolve(), self.m.new_agent()

    def files(self, **texts):
        for name, text in texts.items():
            path = Path(name.replace("__", "/").replace("_", "."))
            path.parent.mkdir(parents=True, exist_ok=True), path.write_text(text)

    def outputs(self, *codes, asks=False):
        """What the model gets for each of these, each in a message of its own, all in one chat."""
        out = []
        for code in codes:
            out.append(self.play(py(f"import warnings; warnings.simplefilter('ignore')\n{code}"), "done", agent=self.agent)[1][-1]["output"].strip())
            self.assertEqual(self.agent["allowed"], {}, "nothing is asked")
        return out

    def held(self, top="."):
        return {str(p.relative_to(top)): p.read_bytes() for p in Path(top).rglob("*") if p.is_file()}

    def test_every_way_to_lose_a_file(self):
        ways = {"os.remove('a.txt')": "deleted", "Path('a.txt').unlink()": "deleted", "shutil.rmtree('sub')": "deleted", "open('a.txt', 'w').write('x')": "changed",
                "write('a.txt', 'x')": "changed", "replace('a.txt', 'on', 'x')": "changed", "open('a.txt', 'a').write('x')": "changed", "os.truncate('a.txt', 1)": "changed",
                "open('new', 'w').write('x'); os.replace('new', 'a.txt')": "changed", "open('new', 'w').write('x'); shutil.copy('new', 'a.txt')": "changed",
                "sh('rm a.txt')": "deleted", "sh('rm -rf sub')": "deleted", "sh('rm *.txt')": "deleted", "sh('echo x > a.txt')": "changed", "sh('mv b.txt a.txt')": "changed",
                "sh('cp b.txt a.txt')": "changed", "sh('cat b.txt > a.txt')": "changed", "os.system('rm a.txt')": "deleted", "sh(\"find . -name '*.txt' -delete\")": "deleted", "sh('find sub -type f | xargs rm')": "deleted", "sh('ls *.txt | xargs rm')": "deleted",
                "sh('for f in *.txt; do rm \"$f\"; done')": "deleted", "sh(\"python3 -c 'import os; os.remove(\\\"a.txt\\\")'\")": "deleted", "sh('sort -r -o a.txt b.txt')": "changed", "subprocess.run(['rm', 'a.txt'])": "deleted",
                "with zipfile.ZipFile('z.zip', 'w') as z: z.writestr('a.txt', 'x')\nzipfile.ZipFile('z.zip').extractall()": "changed", "os.chdir('sub'); os.remove('deep/c.txt'); os.chdir('..')": "deleted"}
        for code, word in ways.items():
            with self.subTest(code):
                self.files(a_txt="one", b_txt="two", sub__a_txt="three", sub__deep__c_txt="four")
                before = self.held()
                out = self.outputs(f"{START}\n{code}")[0].splitlines()[-1]
                self.assertRegex(out, rf"^[1-9] older files? {word}: .*; copies are in {self.home}/kept/")
                self.assertTrue(set(before.values()) <= {*self.held().values(), *self.held(out.partition("copies are in ")[2]).values()})
                self.assertTrue(set(before.values()) - set(self.held().values()))
                self.mono("restore", self.agent["id"])
                after = self.held()
                for name, text in before.items():
                    self.assertIn(text, (after.get(name), after.get("{0} (kept){1}".format(*os.path.splitext(name))), "mv b" in code and after["a.txt"]), name)
                self.agent = self.m.new_agent()
                subprocess.run("rm -rf *", shell=True)
        self.assertEqual(os.stat(self.home / "kept").st_mode & 0o777, 0o700)

    def test_nothing_newer_is_overwritten(self):
        self.files(a_txt="one")
        first = self.outputs("open('a.txt', 'w').write('two')")[0]
        self.files(a_txt="the user wrote this")
        self.outputs("import os; os.remove('a.txt')")
        self.files(a_txt="and this")
        self.assertIn("a.txt", self.mono("restore").stdout)
        self.mono("restore", "a.txt"), self.mono("restore", "a.txt")
        self.assertEqual({k: v.decode() for k, v in self.held().items()}, {"a.txt": "and this", "a (kept).txt": "the user wrote this", "a (kept) (kept).txt": "one"})
        self.assertIn("No copies are kept", self.mono("restore").stdout)
        self.assertIn("1 older file changed: a.txt; copies are in", first)

    def test_the_owner_brings_them_back(self):
        self.files(shop__old_txt="one", shop__sub__b_txt="two", other__old_txt="three")
        self.outputs("import shutil\nshutil.rmtree('shop/sub'); shutil.rmtree('other'); open('shop/old.txt', 'w').write('x')")
        said = self.mono("restore").stdout.replace(os.sep, "/").splitlines()
        self.assertRegex(said[0], time.strftime("%d %b ") + r"\d\d:\d\d  \S*work  3 files: other/old.txt, shop/old.txt, shop/sub/b.txt$")
        self.assertEqual(said[1:], ["", "To bring files back, type mono restore and a part of the name, such as: mono restore old.txt"])
        Path("shop/sub").write_text("a file has the name of the folder now")
        os.chdir("shop")
        out = self.mono("restore", ".txt").stdout.replace(os.sep, "/").splitlines()
        self.assertEqual(out[:4], ["old (kept).txt", "sub (kept)/b.txt", "2 files are back.", "What has (kept) in its name stands beside something newer."])
        self.assertRegex(out[4], "^1 file is not brought back, from other folders: .*work. Go there and type the same.$")
        self.assertEqual((Path("old (kept).txt").read_text(), Path("sub (kept)/b.txt").read_text()), ("one", "two"))
        self.assertEqual(self.mono("restore", self.agent["id"]).stdout.splitlines()[-1], "1 file is back.")  # a chat is meant as a whole
        self.assertEqual(Path("../other/old.txt").read_text(), "three")

    def test_a_crash_in_the_middle(self):
        for i in range(300):
            Path(f"f{i}.txt").write_text(f"text {i}")
        before = self.held()
        code = "import os, signal\nfor i in range(300):\n    os.remove(f'f{i}.txt') if i % 2 else open(f'f{i}.txt', 'w').write('x')\n    if i == 200: os.kill(os.getpid(), signal.SIGKILL)"
        body = (f"import sys, os; sys.path[:0] = [{str(test_core.ROOT)!r}, {str(test_core.ROOT / 'tests')!r}]; import test_core; m = test_core.boot({str(self.home)!r})\n"
                f"from fake_server import FakeServer; s = FakeServer(('python', {{'code': {code!r}, 'note': 'x'}}), 'done')\n"
                "m.config({'model': 'f', 'models': {'f': {'base_url': s.url, 'model': 'f', 'context': 100000}}}); m.turn(m.new_agent(), 'go')")
        self.assertEqual(subprocess.run([sys.executable, "-c", body], capture_output=True).returncode, -signal.SIGKILL)
        self.assertLess(len(self.held()), 201 + 1)
        self.mono("restore", ".txt")
        after = self.held()
        for name, text in before.items():
            self.assertIn(text, (after.get(name), after.get(name.replace(".txt", " (kept).txt"))), name)

    def test_one_older_file_over_another_stops(self):
        self.files(a_txt="one", b_txt="two", sub__a_txt="three")
        before = self.held()
        for code in ("os.rename('a.txt', 'b.txt')", "os.replace('a.txt', 'b.txt')", "shutil.move('a.txt', 'b.txt')", "shutil.move('a.txt', 'sub')", "shutil.copy('a.txt', 'sub')",
                     "shutil.copy2('a.txt', 'b.txt')", "Path('a.txt').replace('b.txt')", "for f in ('a.txt', 'b.txt'): os.rename(f, 'c.txt')"):
            out = self.outputs(f"{START}\n{code}")[0]
            self.assertRegex(out, r"FileExistsError: \S+ already exists and is another file; nothing was moved. Choose another name or ask.", code)
            if "c.txt" in code:
                self.assertEqual(Path("c.txt").read_text(), "one")
                os.rename("c.txt", "a.txt")
            self.assertEqual(self.held(), before, code)

    def test_too_large_to_keep_is_asked(self):
        self.files(a_txt="one", b_txt="two")
        self.m.s["live"]["kept"]["clone"] = lambda *_: (_ for _ in ()).throw(OSError("No space left on device"))
        out = self.outputs("open('a.txt', 'w').write('x')", "import os\nos.remove('b.txt')")
        self.assertIn("did not allow this: change or delete files without a copy", out[0])
        self.assertIn("1 older file deleted: b.txt", out[1])  # a second name needs no space
        self.assertEqual(Path("a.txt").read_text(), "one")

    def test_old_ones_go_and_it_can_be_off(self):
        self.files(a_txt="one", b_txt="two", c_txt="x" * 3000, d_txt="y" * 3000, e_txt="five")
        self.outputs("import os; os.remove('a.txt')", "os.remove('b.txt')")
        tries = sorted((self.home / "kept").glob("*/*"))
        old = tries[0].with_name(str(int(tries[0].name) - 15 * 86400 * 10 ** 6))
        tries[0].rename(old)
        self.m.new_agent()
        self.assertEqual([p.name for p in (self.home / "kept").glob("*/*")], [tries[1].name])
        self.m.config({"kept": [14, 0.000004]})
        self.outputs("os.remove('c.txt')", "os.remove('d.txt')")
        self.m.kept()
        self.assertEqual([p.name for p in (self.home / "kept").rglob("*") if p.is_file()], ["d.txt"])
        self.m.config({"kept": 0})
        self.assertEqual(self.outputs("os.remove('e.txt')"), [""])
        self.m.kept()
        self.assertEqual(list((self.home / "kept").rglob("*.txt")), [])

    def test_the_agents_own_files_and_moves_are_no_loss(self):
        self.files(a_txt="b\na\n", b_txt="two\n", c_txt="three\n", d_txt="four\n", e_txt="five\n", in__1_txt="1\n", in__2_txt="2\n", in__3_txt="3\n", in__sub__4_txt="4\n",
                   log_txt="line 1\n", photos__IMG1_jpg="p1", photos__IMG2_jpg="p2")
        jobs = [
            "print(open('a.txt').read())", "for p in sorted(glob.glob('in/*.txt')): os.rename(p, p.replace('in/', 'in/letter '))",
            "for i, p in enumerate(sorted(Path('photos').iterdir())): p.rename(p.with_name(f'2024-{i}.jpg'))",
            "sh('mkdir -p by && mv c.txt d.txt by/')", "sh('cp a.txt a.copy.txt')", "shutil.copytree('in', 'in2')", "shutil.move('in/sub', 'moved')",
            "with zipfile.ZipFile('all.zip', 'w') as z: z.write('a.txt')", "with zipfile.ZipFile('all.zip') as z: z.extractall('unpacked')",
            "write('report.md', '# r\\n')", "write('report.md', '# better\\n')", "os.remove('report.md')", "sh('sort a.txt > sorted.txt')", "sh('sort -r a.txt > sorted.txt')", "os.remove('sorted.txt')",
            "db = sqlite3.connect('x.db'); db.execute('create table t (a)'); db.commit(); db.close()", "sh('tar czf all.tgz in photos')", "sh('mkdir -p u && tar xzf all.tgz -C u')",
            "sh('for f in in2/*.txt; do cp \"$f\" \"$f.bak\"; done')", "sh('git init -q . && git add a.txt')", "os.rename('b.txt', 'tmp'); os.rename('e.txt', 'b.txt'); os.rename('tmp', 'e.txt')",
            "os.makedirs('out', exist_ok=True)\nfor p in glob.glob('photos/*'): shutil.copy2(p, 'out')", "for p in glob.glob('photos/*'): shutil.copy2(p, 'out')",
            "Path('out/list.txt').write_text('\\n'.join(sorted(os.listdir('out'))))", "sh('cd out && mv list.txt names.txt')", "subprocess.run(['cp', '-R', 'by', 'by2'], check=True)",
            "sh('cp -n a.txt b.txt; mv -n a.copy.txt b.txt; true')", "sh('for f in photos/*.jpg; do mv \"$f\" \"${f%.jpg}.jpeg\"; done')", "os.rename('by', 'BY')", "sh('echo hi > t; rm t')",
            "open('t.py', 'w').write('print(1)'); sh('python3 t.py; rm t.py')", "sh('wc -l log.txt; cat a.txt | sort | head -1')"]
        out = self.outputs(*[f"{START}\n{job}" for job in jobs])
        self.assertEqual((len(out), out[0]), (32, "b\na"))
        for job, said in zip(jobs, out):
            self.assertNotRegex(said, "Error|older|exists", job)
        self.assertEqual([p for p in (self.home / "kept").rglob("*") if p.is_file()], [])

    def test_a_renamed_circle_and_the_row_for_the_owner(self):
        for i in range(5):
            Path(f"n{i}.txt").write_text(f"text {i}\n")
        self.files(gone_txt="g\n")
        self.outputs("import os\nfor i in range(5): os.rename(f'n{i}.txt', f't{i}')\nfor i in range(5): os.rename(f't{i}', f'n{(i + 1) % 5}.txt')\nos.remove('gone.txt')")
        done = self.agent["items"][-1]
        self.assertEqual(sorted((f["from"], f["path"]) for f in done["files"] if f.get("word") == "renamed"), [(f"n{i}.txt", f"n{(i + 1) % 5}.txt") for i in range(5)])
        self.assertEqual((len(done["files"]), done["kept"]), (6, self.agent["id"]))
        self.m.s.setdefault("ui", {})
        rows = ["".join(s[0] for s in row["spans"]).strip() for row in self.m.transcript(100)][-3:]
        self.assertEqual(rows, ["5 files renamed", "gone.txt  deleted  -1", f"mono restore {self.agent['id']} brings the old files back"])


if __name__ == "__main__":
    unittest.main(warnings="ignore")

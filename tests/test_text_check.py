"""text-check.py run as the human-text skill runs it: a real file, the exit code and the report."""
import os
import subprocess
import sys

from conftest import SCRIPTS


def run(*args, stdin=b""):
    result = subprocess.run([sys.executable, str(SCRIPTS / "text-check.py"), *args], input=stdin, capture_output=True,
                            env=dict(os.environ, PYTHONIOENCODING="cp1252"), timeout=60)
    return result.returncode, result.stdout.decode("utf-8"), result.stderr.decode("utf-8")


def test_a_clean_file_passes_and_a_finding_names_its_line(tmp_path):
    text = tmp_path / "fala.txt"
    text.write_text("Ache a chave.\nAbra esta porta — já.\n", encoding="utf-8")
    code, out, _ = run(str(text))
    assert code == 1
    assert "{}:2: dash".format(text) in out and "{}:2: este/isto".format(text) in out and ":1:" not in out
    text.write_text("Ache a chave. Ela está no quarto.\n", encoding="utf-8")
    assert run(str(text))[0] == 0


def test_children_adds_pressure_and_length_only_when_asked():
    line = ("Peça para a mamãe comprar agora mais uma vida para o seu bichinho não ficar muito triste.\n").encode("utf-8")
    assert run("-", stdin=line)[0] == 0
    code, out, _ = run("--children", "-", stdin=line)
    assert code == 1 and "buying pressure" in out and "over 12" in out


def test_bad_usage_never_looks_like_a_clean_text(tmp_path):
    assert run()[0] == 2
    assert run("--max-words", "x", "-")[0] == 2
    assert run("--unknown", "-")[0] == 2
    assert run(str(tmp_path / "missing.txt"))[0] == 2

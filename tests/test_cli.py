import shutil

from bankledger.cli import main


def test_convert_and_layouts(tmp_path, samples, capsys):
    data, out = tmp_path / "data", tmp_path / "out"
    assert main(["convert", str(samples / "peacock_2026-10.pdf"), "--data", str(data), "--out", str(out),
                 "--account", "Tamarind", "--yes", "--ledger", "Peacock Bank A/c"]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert any(n.endswith("_ledger.xlsx") for n in names) and any(n.endswith("_tally.xml") for n in names)
    assert any(n.endswith("_check-report.html") for n in names)
    # second month: the saved layout is used, no --yes needed
    assert main(["convert", str(samples / "peacock_2026-11.pdf"), "--data", str(data), "--out", str(out),
                 "--account", "Tamarind"]) == 0
    main(["layouts", "--data", str(data)])
    o = capsys.readouterr().out
    assert "Ties out" in o and "approved" in o


def test_convert_new_layout_without_yes_is_not_saved(tmp_path, samples, capsys):
    assert main(["convert", str(samples / "kite_2026-10.pdf"), "--data", str(tmp_path / "d"), "--out",
                 str(tmp_path / "o")]) == 1
    assert "Not saved" in capsys.readouterr().out


def test_convert_locked_and_failing(tmp_path, samples, monkeypatch, capsys):
    d = str(tmp_path / "d")
    assert main(["convert", str(samples / "monsoon_2026-10_locked.pdf"), "--data", d, "--yes"]) == 1   # no password
    monkeypatch.setenv("BANKLEDGER_PASSWORD", "RAVI1507")
    assert main(["convert", str(samples / "monsoon_2026-10_locked.pdf"), "--data", d, "--yes",
                 "--out", str(tmp_path / "o")]) == 0
    monkeypatch.delenv("BANKLEDGER_PASSWORD")
    assert main(["convert", str(samples / "neem_2026-10.pdf"), "--data", d, "--account", "Neem", "--yes",
                 "--out", str(tmp_path / "o2")]) == 2
    assert not (tmp_path / "o2").exists() or not any((tmp_path / "o2").iterdir())
    assert main(["convert", str(samples / "neem_2026-10.pdf"), "--data", d, "--account", "Neem",
                 "--export-with-failures", "--out", str(tmp_path / "o3")]) == 2
    assert any("with-failures-marked" in p.name for p in (tmp_path / "o3").iterdir())
    assert "FAILS" in capsys.readouterr().out


def test_watch_once(tmp_path, samples):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copy2(samples / "peacock_2026-10.pdf", inbox)
    d = str(tmp_path / "d")
    main(["convert", str(samples / "peacock_2026-10.pdf"), "--data", d, "--account", "T", "--yes",
          "--out", str(tmp_path / "x")])
    shutil.copy2(samples / "peacock_2026-11.pdf", inbox)
    before = {p.name: p.stat().st_mtime for p in inbox.iterdir()}
    assert main(["watch", str(inbox), "--data", d, "--account", "T", "--once", "--out", str(tmp_path / "w")]) == 0
    assert {p.name: p.stat().st_mtime for p in inbox.iterdir()} == before     # the folder is only read
    assert any(p.name.endswith("_ledger.xlsx") for p in (tmp_path / "w").iterdir())


def test_samples_command(tmp_path):
    assert main(["samples", "--out", str(tmp_path / "s")]) == 0
    assert (tmp_path / "s" / "truth.json").exists()

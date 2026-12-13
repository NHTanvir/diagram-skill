import json

import pytest

from diagram_skill.cli import main


def test_build_check_and_svg(tmp_path, capsys):
    spec, out, svg = tmp_path / "d.txt", tmp_path / "d.drawio", tmp_path / "d.svg"
    spec.write_text("a -> b: go\na\nb", "utf-8")
    assert main(["build", str(spec), "--svg", str(svg)]) == 0
    assert svg.read_text("utf-8").startswith("<svg")
    first = out.read_bytes()
    assert main(["build", str(spec)]) == 0 and out.read_bytes() == first
    capsys.readouterr()
    assert main(["check", str(out), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["total"] == 0 and report["files"][0]["pages"][0]["nodes"] == 2
    assert main(["svg", str(out), "--page", "2"]) == 1


def test_findings_exit_2(tmp_path, capsys):
    file = tmp_path / "d.drawio"
    cell = '<mxCell id="{}" vertex="1" parent="1"><mxGeometry x="{}" width="80" height="80" as="geometry"/></mxCell>'
    cells = cell.format("a", 0) + cell.format("b", 40)
    file.write_text(
        f'<mxGraphModel><root><mxCell id="0"/><mxCell id="1"/>{cells}</root></mxGraphModel>', "utf-8"
    )
    assert main(["check", str(file)]) == 2
    assert "overlap: 'a' and 'b' overlap" in capsys.readouterr().out


def test_errors_exit_1(tmp_path, capsys):
    spec = tmp_path / "bad.txt"
    spec.write_text("a\na -> ", "utf-8")
    assert main(["build", str(spec)]) == 1
    assert f"{spec}:2: an edge needs a node" in capsys.readouterr().err
    assert not (tmp_path / "bad.drawio").exists()
    assert main(["check", str(tmp_path / "missing.drawio")]) == 1
    assert capsys.readouterr().out == ""
    assert main(["build", str(spec), "-o", str(spec)]) == 1
    with pytest.raises(SystemExit) as caught:
        main(["check"])
    assert caught.value.code == 1

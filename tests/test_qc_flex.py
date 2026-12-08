"""Флексы, которые studiomdl не принимает: вырезаются целиком"""

from src.services import qc_flex

_QC = '''$modelname "hat.mdl"
$model "hat" "hat.smd" {
	flexfile "hat_01.vta"
	{
		defaultflex frame 0
		flex "a+b" frame 1
	}
	flexcontroller a+b range 0 1 "a+b"
	localvar x
	% = x
	eyeball "r" "bone" 0 0 0 "mat" 1 1 "iris" 1
}
$sequence "idle" "idle.smd"
'''.splitlines(keepends=True)


def test_only_flex_lines_are_cut():
    assert qc_flex.unsafe(_QC)
    left = ''.join(qc_flex.without(_QC))
    assert 'flex' not in left and 'localvar' not in left and '%' not in left
    assert 'eyeball' in left and '$sequence' in left
    assert left.count('{') == left.count('}') == 1


def test_drop_says_when_there_is_nothing_to_cut(tmp_path):
    qc = tmp_path / 'hat.qc'
    qc.write_text(''.join(_QC), encoding='utf-8')
    assert qc_flex.drop(str(qc))
    assert not qc_flex.drop(str(qc))

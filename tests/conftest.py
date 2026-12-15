import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from keyfall.model import Hand, KeySignature, Note, Score, Tempo, TimeSignature


@pytest.fixture
def sample_score() -> Score:
    """两小节 4/4：右手三个音，左手一个全音符加一个全休止。"""
    score = Score(divisions=480, title="Sample", composer="keyfall")
    score.time_signatures.append(TimeSignature(0, 4, 4))
    score.key_signatures.append(KeySignature(0, 0))
    score.tempos.append(Tempo(0, 120.0))
    score.add(Note(72, 0, 480, Hand.RIGHT))
    score.add(Note(74, 480, 480, Hand.RIGHT))
    score.add(Note(76, 960, 960, Hand.RIGHT))
    score.add(Note(48, 0, 1920, Hand.LEFT))
    score.add(Note(None, 1920, 1920, Hand.LEFT))
    score.sort()
    return score

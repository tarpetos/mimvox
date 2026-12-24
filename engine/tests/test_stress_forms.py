import re

import pytest
from mimvox_engine import backends
from mimvox_engine.backends import omnivoice_text

# None is what the OmniVoice worker and voice design pass.
BACKENDS = [None, *(backend.name for backend in backends.all_backends())]

TEXTS = [
    "Настоящая м+ука.",
    "Співак+ом співав.",
    "Стары з+амак.",
    "+он",
    "ЗАМ+ОК",
    "+О",
    "м'+ясо",
    "а\u0300втомо\u0300тог+онщих",
    "2уг+ол",
]


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("lang", ["uk", "ru", "be"])
def test_a_plus_and_an_acute_give_the_same_text(lang, backend):
    acute = [re.sub(r"\+(.)", "\\1\u0301", text) for text in TEXTS]
    assert [omnivoice_text.normalize(text, lang, backend=backend) for text in TEXTS] == [
        omnivoice_text.normalize(text, lang, backend=backend) for text in acute
    ]

from corpusdelta.schemas.interpretation import Level2SynthesisInput


def has_substantive_level1_input(synthesis_input: Level2SynthesisInput) -> bool:
    """Return whether validated Level 1 authority contains substantive observations."""

    return bool(synthesis_input.observation_catalog)

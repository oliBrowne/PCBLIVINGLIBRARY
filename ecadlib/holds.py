"""Hold wording that more than one module writes or matches, kept in one place.

A hold reason is written in one module and recognised in another (ds_route sorts a datasheet read's review lines into
hard holds and advice; the release check and change control filter their own reasons). When the recogniser copies the
words instead of naming them, rewording the writer quietly changes the decision: a hard hold becomes advice. So the
words live here, both sides name them, and this module imports nothing, so the lightest module (ds_route, imported for
token counts and page texts alone) can use it without loading the datasheet reader.

    python3 -m tests.run_all test_holds"""

# a self-check line that is no longer advice (ds_route.SOFT_FAILED): the read's body is not the body its own name
# states, by more than a rounded name explains (over a quarter of the side and 0.5 mm): the pads are placed from it
TOO_FAR = "too far apart to build from"
# ... and one more: the name and the pin table both give an exposed pad the read left out
NO_EP = "the part would be built without its exposed pad"

# a held change to a released part that no release check or --allow clears (`ecadlib part approve`): release_check,
# change_gate and change_cli write it, and each drops its own earlier one by this prefix before adding the new one
CHANGE_HOLD = "change control:"

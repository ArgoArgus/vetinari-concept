#!/usr/bin/env bash
# After the seed: Martin, the embeds, and the demo's pipeline and widgets on main (playgroundctl demo-publish).
# --add-only: the ops image's copy may be older than main; changes to them go on main from a checkout
# (task ctl -- demo-publish), never from here.
exec playgroundctl demo-publish --add-only

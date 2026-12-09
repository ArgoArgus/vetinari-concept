"""projects-sync: who owns which file, and which way a difference goes."""

import hashlib
import subprocess

from playgroundctl.projects import blob_sha, plan, platform_owned


def test_blob_sha_is_gits():
    data = b"hello\n"
    want = subprocess.run(["git", "hash-object", "--stdin"], input=data, capture_output=True).stdout.decode().strip()
    assert blob_sha(data) == want == hashlib.sha1(b"blob 6\0hello\n").hexdigest()


def test_the_platform_owns_its_guidance_and_people_own_the_rest():
    assert all(platform_owned(p) for p in ("CLAUDE.md", "README.md", ".gitignore", ".claude/skills/build-widget/SKILL.md",
                                           "widgets/README.md"))
    assert not any(platform_owned(p) for p in ("widgets/station_map.py", "widgets/scopes.py", "apps/x.py",
                                               "catalog/transit.md", "docs/CLAUDE.md"))


def test_differences_go_the_owners_way():
    seed = {"CLAUDE.md": b"new guide", "README.md": b"same", "widgets/a.py": b"old", "widgets/gone.py": b"x",
            ".claude/skills/new/SKILL.md": b"skill"}
    main = {"CLAUDE.md": blob_sha(b"old guide"), "README.md": blob_sha(b"same"), "widgets/a.py": blob_sha(b"merged"),
            "apps/new.py": blob_sha(b"app"), ".claude/skills/other/SKILL.md": blob_sha(b"theirs")}
    assert plan(seed, main) == {
        "push": [".claude/skills/new/SKILL.md", "CLAUDE.md"],       # the platform's: copy here -> Gitea
        "pull": ["apps/new.py", "widgets/a.py"],                     # people's: Gitea -> copy here
        "seed_only": ["widgets/gone.py"],
        "main_only_platform": [".claude/skills/other/SKILL.md"],
    }

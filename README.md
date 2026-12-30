# Bullet

**The silver bullet for code reviews.**

![Silver bullets launch, become trains, and arrive in Bullet: a pull request as one picture](assets/bullet.webp)

<sub>The last part is the real tool on a real pull request, [Flask #5812](https://github.com/pallets/flask/pull/5812). The working agents are a demo scene: press Option+Shift+A (Alt+Shift+A) to see it.
🔊 [Watch the film with sound](https://cdn.jsdelivr.net/gh/roman-rr/bullet@main/assets/bullet-film.mp4).</sub>

It removes the pull request bottleneck with a visual layer: see the whole change before you read a line.

**Ship faster. Fast-forward your deployments.**

- ⚡ **70 files in one look.** The whole pull request on one screen, in seconds.
- 🎯 **Know where to look first.** Big changes look big. Small ones stay small.
- 🔀 **Moved code is not new code.** Bullet shows what only changed places, so you don't read it twice.
- ✅ **Never lose your place.** Mark what you've seen, it fades, and the bar fills up.
- 🔒 **No AI, no guessing, no upload.** The same code always gives the same picture, on your own machine.
- 🚀 **The goal: ship 20× faster.** Time your next review with and without Bullet, and tell us what you got.

⭐ **If Bullet saves you a review, please star it. It helps us grow.**

Bullet turns a change into one picture. A column holds files in path order. A brick is a function,
a class, or the code between them, and its height is its number of lines. Positions come from paths
and source order only, so the same code always gives the same picture, and before and after can be
flipped in place.

## Install with Claude Code

```sh
mkdir -p ~/.claude/skills/bullet
curl -fsSL https://raw.githubusercontent.com/roman-rr/bullet/main/skill/SKILL.md -o ~/.claude/skills/bullet/SKILL.md
```

Then say "install Bullet". It asks which repos to show, sets everything up in Docker and gives you the links.

## Run it yourself

Python 3.12 or newer, git, and `gh` when you give a PR number. A Python repo needs nothing installed.

TypeScript and JavaScript are read with tree-sitter (`pip install tree-sitter tree-sitter-typescript`;
the Docker image has it). Without it those files are drawn as one block each.

```sh
python3 -m bullet <path to a git clone> <PR number>          # needs gh, signed in for that repo
python3 -m bullet <path to a git clone> <base>..<head>       # any two commits or branches
python3 -m bullet <clone> 123 --open                         # open the page when done
python3 -m bullet <clone> 123 --pr-only                      # leave the rest of the repo out
```

It writes one self-contained HTML file to `local/out/` and reads the repo through git objects only:
no checkout, nothing written into the repo. No model is called.

## Serve

Instead of writing files, Bullet can answer by address:

| Address | Picture |
|---|---|
| `/<repo>/pull/<number>` | a pull request |
| `/<repo>/compare/<base>..<head>` | any two commits or branches |
| `/<repo>` | the whole repo as it stands |

Several repos: `BULLET_REPOS=<owner>/<a>,<owner>/<b>`, or `--repo` more than once.

On this machine:

```sh
python3 -m bullet serve --repo <path to a clone>        # then open http://127.0.0.1:8642/
```

In a container:

```sh
docker build -t bullet .
docker run -d --name bullet -p 127.0.0.1:8642:8642 \
  -e BULLET_REPOS=<owner>/<name> \
  -e GITHUB_TOKEN=<a token that can read the repo> \
  -v <path to a clone>:/seed/<name>:ro \
  -v bullet-data:/data bullet
```

- The server never writes to a clone it is given. It keeps its own bare copy under the data folder and fetches into that.
- A pull request of a private repo needs a GitHub token: from `GITHUB_TOKEN`, or from `gh` when it runs on this machine.
- The `/seed` mount is optional. It saves the first download and lets `/compare` see local branches.
- Pictures are cached by the two commits they show. `?fresh=1` draws one again.
- The saved view of a repo (where you put each package) is kept on the server in SQLite, so it is the same in every browser.
- There is no sign-in. Keep the port on 127.0.0.1.
- Charts written in a pull request's description (mermaid) are drawn in the Description panel. The Docker image carries
  the library. Outside Docker, put `mermaid.min.js` into `static/` beside the `bullet/` folder; without it a chart stays as text.

## What the picture shows

| You see | It means |
|---|---|
| A brick | A function or class. Darker bricks are the code between them |
| Its height | Its lines |
| Blue, yellow, green | New, changed, moved from elsewhere |
| A dashed outline | Not there in this view: removed, moved away, or not yet written |
| Rows inside a brick | Its lines of code, as long and as indented as they are. A dark step shape is deep nesting |
| A wide sheet | One file that runs over several columns |
| Lines over the top | Imports between packages that the change added or removed |

Keys: `B` flips before and after, `C` turns colours off, `1` and `2` switch between the change and
the whole repo, `M` shows marks (sensitive paths, tests, copies), `E` opens the pull request's
description beside the picture, `?` lists the rest.

## How the repo grew

On a served page, `T` or the Growth button turns the whole repo into a timeline. Every package keeps
its place and fills up as it stood after each step of the main line; the colours inside are who added
its lines, read from the commits each merge brought in. Drag the chart at the bottom, step with the
arrows, or press space to play. It counts code files only, by package, not by function.

## How a block is matched

Before colouring, every function and class is matched between the two versions:

1. the same file and name;
2. an identical body somewhere else: moved;
3. a similar body: moved, then edited.

So a file split into a package shows as moves, not as one delete and many adds.

## Layout

- `bullet/gitio.py` reads git; `pycode.py` reads one Python file; `model.py` matches and builds the model.
- `conventions.py` reads kinds of file, packages and sensitive paths from names and extensions.
- `layout.py` places everything; `render.py` and `viewer/` write and draw the page.
- `server.py` answers by address and keeps the saved views; `authors.py` reads who wrote what; `aisigns.py` finds code that meets a model.
- `tools/review.sh` screenshots a page in several states; `tools/quiz.py` builds a made-up project with planted faults.
- `local/` is not committed: pictures and per-repo config hold the code and paths of the repo under review.

## Tests

```sh
python3 -m unittest discover -s tests
```

## Licence

Source available under the [Functional Source License, FSL-1.1-ALv2](LICENSE.md). You may read it, run it, change it
and host it for yourself or your company, free. You may not sell it or offer it to others as a competing product.
Each version becomes Apache 2.0 two years after it is published. Other people's work in it: [NOTICE.md](NOTICE.md).

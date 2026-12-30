---
name: bullet
description: Use when the user wants to SEE a pull request, a branch or a whole repo as a picture, or asks to install, start, update or fix Bullet. It installs Bullet in Docker on this machine if it is not there, starts it, and opens the page. Examples - "open PR 123 in Bullet", "show me the picture of this pull request", "install Bullet", "Bullet shows an old picture", "add my other repo to Bullet".
---

# Bullet: a pull request as a picture

Bullet draws a pull request as one picture: packages, files and functions as blocks sized by their lines, with
what changed in colour. It runs on this machine, in Docker, and reads the repos through GitHub with the user's
own sign-in. No code is sent anywhere else, and no model is called.

It reads Python, TypeScript and JavaScript into functions. A file in any other language is drawn as one block.

## Before anything

Check all of these at once, then help with whatever is missing, one thing at a time. Do not stop at an error.

```sh
docker info >/dev/null 2>&1 && echo "docker ok" || echo "docker missing or not running"
git --version; gh --version | head -1; gh auth status
```

| Missing | macOS | Windows | Linux |
|---|---|---|---|
| Docker | [Docker Desktop](https://www.docker.com/products/docker-desktop/), then open it once | the same | [docs.docker.com/engine/install](https://docs.docker.com/engine/install/) |
| `git` | `brew install git` | `winget install Git.Git` | the system's package manager |
| `gh` | `brew install gh` | `winget install GitHub.cli` | [cli.github.com](https://cli.github.com) |

Ask before installing anything. On Windows, run the commands of this guide in Git Bash or WSL.

**Signing in to GitHub.** The user does this in a terminal window of their own, because it waits for them:

```sh
gh auth login --hostname github.com --git-protocol https --web
```

Tell them what will happen: it shows a one-time code, they press Enter, the browser opens, they type the code in and
press Authorize. Then check it yourself with `gh auth status`. If their company's repos do not show up later, run
`gh auth refresh --hostname github.com` the same way and press Authorize beside the company's name.

A user who only wants to look at public repos can skip the sign-in.

## 1. Is it already running?

```sh
docker ps --filter name=bullet --format '{{.Status}}'
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8642/
```

`Up ...` and `200`: go to step 4. Anything else: steps 2 and 3.

## 2. Install, once

```sh
git clone https://github.com/roman-rr/bullet ~/.bullet/src    # later: git -C ~/.bullet/src pull --ff-only
docker build -t bullet ~/.bullet/src
```

## 3. Choose the repos, and start

Bullet reads **only the repos it is given**, never the whole computer and never the whole GitHub account. List what
the user has in the languages Bullet reads best, the most recently worked on first:

```sh
gh api 'user/repos?sort=pushed&per_page=50' \
  --jq '.[] | select(.language=="Python" or .language=="TypeScript" or .language=="JavaScript") | "\(.full_name)  \(.language)"'
```

**Recommend one**, do not only show the list: the first with a pull request worth looking at (step 5 says how to find
it). Say why in one line, and let the user choose another or add more. Any public repo works too.

Nothing suitable, or not signed in? Recommend `pallets/flask`, a well-known public project.

Then ask how it may sign in, before running the next command:

- **Their own `gh` sign-in** (`$(gh auth token)`): the quickest. Bullet only reads with it, but the token itself can
  do whatever they can do on GitHub.
- **A token for the chosen repos only**, safer for work repos: github.com/settings/personal-access-tokens, those
  repos, with read access to Contents and Pull requests. They put it in the command themselves; never ask to see it.
- **No token**: enough for public repos. Leave the `GITHUB_TOKEN` line out.

The token stays on this machine.

```sh
docker rm -f bullet 2>/dev/null
docker run -d --name bullet -p 127.0.0.1:8642:8642 \
  -e BULLET_REPOS=<owner>/<name>,<owner>/<other> \
  -e GITHUB_TOKEN="$(gh auth token)" \
  -v bullet-data:/data bullet
docker logs bullet | tail -1      # expect: Bullet on http://0.0.0.0:8642/ ... token: yes
```

Then fetch each repo now, so that the user does not wait on an empty page later. The first download of a repo can
take a minute or more; it happens once. Tell the user that this is what is running.

```sh
curl -s -o /dev/null -w '%{http_code}\n' --max-time 600 http://127.0.0.1:8642/<name>      # 200: ready
```

Anything but 200 is usually a broken download: run the same line once more before looking for another cause.

- **A large repo they have cloned:** add `-v <path to the clone>:/seed/<name>:ro` for a faster first start.
- **A repo that is only on this computer:** add `-v <path>:/work/<name>:ro` and put `/work/<name>` in `BULLET_REPOS`.
  It has no pull requests; open two branches with `/compare/`.

A folder given this way is only read.

## 4. Open

| The user asks for | Address |
|---|---|
| a pull request | `http://127.0.0.1:8642/<name>/pull/<number>` |
| the whole repo | `http://127.0.0.1:8642/<name>` |
| two commits or branches | `http://127.0.0.1:8642/<name>/compare/<base>..<head>` |
| the list of repos | `http://127.0.0.1:8642/` |

`<name>` is the repo's name without its owner. Open it with `open` on macOS, `xdg-open` on Linux, `start` on
Windows. The first picture of a large repo takes some seconds; after that it is kept.

## 5. After an install: the first look

Do not open the newest pull request blindly: a one-line fix shows nothing. Find one of a good size, 10 to 80 files:

```sh
gh pr list --repo <owner>/<name> --state all --limit 40 --json number,title,changedFiles,state \
  --jq '[.[] | select(.changedFiles >= 10 and .changedFiles <= 80)][:3][] | "\(.number)  \(.changedFiles) files  \(.state)  \(.title)"'
```

Prefer an open one: the user may have to review it anyway. None that size? Take the largest there is. For
`pallets/flask` open number 5812: two central parts of the project merged into one, across 36 files.

Open it for the user, then give the links, not instructions: that pull request, one or two others with their titles,
and the whole repo. Say what to try, in this order and no longer than this:

1. Look at the whole picture first: which packages lit up, and how much of each.
2. Drag the **Depth** slider: packages, files, functions, lines.
3. Click a block to read its code. Press `E` for what the author says the change does.
4. Right click what you have checked and mark it reviewed. It fades, and the bar at the bottom right fills.
5. Press `T` to see how the repo grew, and who built which part.

`?` lists every key.

## Rules

- **Never print the token**, and never write it to a file, a log or a message.
- **Keep the port on 127.0.0.1.** The server has no sign-in.
- **Never remove the volume `bullet-data`** unless the user asks. It holds the server's copy of the repos, the
  drawn pictures and where the user placed each package.
- Another repo: add it to `BULLET_REPOS` and run step 3 again.

## Update

```sh
git -C ~/.bullet/src pull --ff-only && docker build -t bullet ~/.bullet/src
```

Then step 3 again. Pictures are drawn again by themselves after an update.

## When it goes wrong

| What happens | Why, and what to do |
|---|---|
| A pull request gives an error page about a token | The container has no token, or the token cannot read that repo. Check `gh auth status`, then step 3 |
| The picture is from before the last push | A new push draws a new picture by itself. To draw the same commits again, add `?fresh=1` |
| `port is already allocated` | Something else uses 8642. Use `-p 127.0.0.1:8650:8642` and that port in the addresses |
| TypeScript files are single blocks | The image is old. Run the update |

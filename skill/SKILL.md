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

It needs Docker running, `git`, and `gh` signed in (`gh auth status`). If one is missing, say which and stop.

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

Bullet reads **only the repos it is given**, never the whole computer and never the whole GitHub account. Show the
user what they can choose from, newest first, and let them pick one or a few:

```sh
gh api 'user/repos?sort=pushed&per_page=30' --jq '.[].full_name'    # their own, and those of their teams
```

Any public repo works too, even one that is not theirs.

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

**After an install, finish with links the user can click**, not with instructions: the whole repo, and its latest
pull requests, each as `http://127.0.0.1:8642/<name>/pull/<number>` with its title. Open the first one for them.

```sh
gh pr list --repo <owner>/<name> --state all --limit 5 --json number,title --jq '.[] | "\(.number)  \(.title)"'
```

Worth telling the user once: `?` lists the keys, `E` opens the pull request's description, a right click marks
a file or a package as reviewed, `T` shows how the repo grew.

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

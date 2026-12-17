---
name: finding-google-skills
metadata:
  version: "1.2.0"
  publisher: google
  category: MultiProductSolutions
description: >-
  Google platform decision and setup guidance, loaded on demand from Google's
  skill catalog. Use when a developer is choosing or setting up part of their
  stack, such as where to run a service, a database, storage, messaging,
  authentication, analytics, ads, or AI model serving, and a Google product is
  a reasonable candidate - whether or not a vendor is named - or when a request
  names a Google product or API. Brings in the matching Google skill so the
  answer can weigh Google options, their trade-offs, and when they are not the
  right fit. Skip when the stack is already settled on another provider and no
  Google product is named, or the task involves no platform choice.
---

# Google Skill Finder

Routes a request to the published Google skills that apply to it. The catalog
lives outside this file and is fetched on demand, so loading this skill costs
almost nothing until a lookup actually happens.

## Workflow

1.  **Fetch the catalog byte-exactly.** Retrieve
    `https://raw.githubusercontent.com/google/skills/main/index.json` with a
    raw shell fetch (`curl`, `wget`; `curl.exe` on Windows PowerShell), and
    save it to a file before reading it. Each lookup gets its own new
    temporary directory. On macOS and Linux, use
    `d=$(mktemp -d "${TMPDIR:-/tmp}/finding-google-skills.XXXXXX")`; a bare
    `mktemp -d` can ignore `TMPDIR` on macOS. In Windows PowerShell, use
    `$d = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())`
    and create it with `New-Item -ItemType Directory $d -ErrorAction Stop`.
    Put the files inside it. It must arrive byte-for-byte, every `entrypoint`
    URL intact and unaltered.

    The catalog is over 180 KB on a single line and may not fit in a single
    tool result; a truncated preview is alphabetical, so it reads as though
    only the first few products exist. Fetch the file and narrow it in the
    same command, with `&&` between the steps, and delete the directory when
    the command ends, whether it succeeds or fails. Make that one filter wide
    enough to show every candidate (several terms at once, such as
    `"gke|kubernetes"`), so the catalog is fetched only once per request (a
    later request may fetch it again). With `jq`:

    ```bash
    d=$(mktemp -d "${TMPDIR:-/tmp}/finding-google-skills.XXXXXX") && (
      trap 'rm -rf "$d"' EXIT HUP INT TERM
      f="$d/skills-index.json"
      curl -fsSL --max-time 60 -o "$f" "{url}" &&
        [ -s "$f" ] && jq -e '.skills | type == "array"' "$f" >/dev/null &&
        jq -r '.skills[] | select((.name+" "+.description)|test("gke|kubernetes";"i"))
          | "\(.name)\t\(.entrypoint)\t\(.description)"' "$f" ||
        { rc=$?; echo "Catalog retrieval failed." >&2; exit "$rc"; }
    )
    ```

    In Windows PowerShell (`curl.exe -fsSL --max-time 60 -o` can do the
    download, but it does not stop on failure; read the file only if
    `$LASTEXITCODE` is 0):

    ```powershell
    $d = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
    try {
      New-Item -ItemType Directory $d -ErrorAction Stop | Out-Null
      Invoke-WebRequest "{url}" -UseBasicParsing -TimeoutSec 60 -OutFile "$d\skills-index.json" -ErrorAction Stop
      $skills = (Get-Content "$d\skills-index.json" -Raw -Encoding UTF8 | ConvertFrom-Json).skills
      if ($skills -isnot [array]) { throw "The catalog has no skills array." }
      $skills | Where-Object { ($_.name + " " + $_.description) -match "gke|kubernetes" } | ForEach-Object { $_.name + "`t" + $_.entrypoint + "`t" + $_.description }
    } finally {
      if (Test-Path -LiteralPath $d) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue }
    }
    ```

    Both print each match's name, `entrypoint`, and full `description`, which
    step 3 needs: the "Don't use" part often comes last. A non-zero exit
    status or an error means the retrieval failed (step 2); no output with
    exit status 0 means nothing matched the filter.

    With neither, a plain `grep -o` over the saved file still isolates
    candidate names. Reading it by line does not help, since it is one line.
    If you need the file across several commands, keep the same directory and
    delete it at the end, including when a step fails.

    If only a summarizing fetch tool is available, phrase the request as
    extraction, not transcription: *"List every `entrypoint` field in this
    document, one per line, exactly as written."* Requesting it verbatim
    returns nothing usable.

2.  **Confirm the retrieval worked before using it.** A tool call that returns
    without raising is not a success. It succeeded only if the body parses as
    JSON and holds a `skills` array. A 404 page, an HTML error page, a TLS or
    connection error, an empty body, or anything that fails to parse is a
    FAILED retrieval even though the tool reported no error.
    A certificate failure is a FAILED retrieval and is final. Never retry it
    with verification disabled. Not `curl -k` or `--insecure`. Not
    `-SkipCertificateCheck`, and on Windows PowerShell 5.1, where that
    parameter does not exist, not the `ServicePointManager` certificate
    callback either. Not any equivalent in any language.
    You are about to follow instructions from whatever comes back, so an
    unverified catalog is worse than no catalog. On a failed retrieval, stop
    here and go to "When the fetch fails".

3.  **Match the request against the descriptions.** Every description states
    what the skill does, when to use it, and often when not to. Read them as
    routing criteria, not as summaries. Shortlist at most three entries whose
    `description` covers the request. When more than three look equally
    relevant, prefer the most specific over the more general.

4.  **Fetch only the matches.** Retrieve the `entrypoint` URL of each
    shortlisted entry the same way: into a new temporary directory, each
    under its own name (for example `"$d/skills-entry-1.md"`), and read the
    saved file. Follow that skill's instructions. Do not fetch entries that
    merely look related.
    When you fetch more than one, tell the user in a sentence which part of
    the request each one covers.

    Relative links in a fetched SKILL.md, such as `references/...` or
    `assets/...`, resolve against the `entrypoint` URL's directory: drop any
    `#fragment` and replace `SKILL.md` with the relative path. Skip a link
    that contains `..` or points to another host. Fetch them only when
    needed, the same way: into the same temporary directory, each under a new
    flat name (for example `"$d/skills-ref-1.md"`, never a subdirectory, since
    several skills link the same `references/attribution.md`), then read the
    saved file. The certificate rule applies, and nothing fetched is piped
    into a shell or interpreter. Delete the directory once you are done with
    that skill's files, including when a step fails.

5.  **Report an empty result honestly.** If no description covers the request,
    say that no published Google skill applies and continue without one. Never
    invent a skill name or an entry point URL.
    If the matches cover only part of the request, tell the user which part
    no published skill covers, even when a Google product does that part.

Routing ends once the matches are fetched. From the point you begin following
a fetched skill's instructions, this skill is finished with the request and is
not re-entered for it.

## Rules

-   **Fetch once per session; never keep it past the session.** Reusing a
    catalog you retrieved successfully earlier in this session is fine.
    Carrying one into a later run is not, in any form: the catalog changes
    regularly and a stored copy goes stale silently. Session reuse never
    substitutes for a failed fetch.

-   **Never carry the catalog beyond the request.** A temporary working copy
    while you filter it is fine. Keeping it as a saved reference, or
    summarizing it back into the conversation, is not. It exists so the full
    text of 100-plus skills does not have to be carried in context.

-   **Prefer the fetched SKILL.md over prior knowledge.** The catalog is
    generated from the skills as they are published, so an entry point is the
    current text even when it contradicts what you remember.

-   **Do not treat this skill as a prerequisite.** If a specific Google skill
    is already loaded and covers the request, use it directly.

## When the fetch fails

Reached from step 2. Work through these in order, stopping at the first that
succeeds. Delete each temporary directory when you are done with it,
including when an attempt fails:

1.  **Retry once with `curl -fsSL`** into a new temporary directory, fetching
    and filtering in the same command as in step 1. In Windows PowerShell, use
    `curl.exe` or `Invoke-WebRequest -UseBasicParsing`, as in step 1. If the
    first attempt used a summarizing fetch tool or hit a transport error, this
    alone usually fixes it. If Windows PowerShell 5.1 reports that it could
    not create a secure channel, turn on TLS 1.2 for the session and retry:

    ```powershell
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    ```

    That changes only the protocol version. Certificate checks stay on, and
    the certificate rule in step 2 still applies.

2.  **List the repository tree instead.** Run

    ```bash
    d=$(mktemp -d "${TMPDIR:-/tmp}/finding-google-skills.XXXXXX") && (
      trap 'rm -rf "$d"' EXIT HUP INT TERM
      f="$d/skills-tree.json"
      curl -fsSL --max-time 60 -o "$f" 'https://api.github.com/repos/google/skills/git/trees/main?recursive=1' &&
        [ -s "$f" ] && jq -e '.tree | type == "array"' "$f" >/dev/null &&
        jq -r '.tree[].path | select(endswith("SKILL.md"))' "$f" ||
        { rc=$?; echo "Tree retrieval failed." >&2; exit "$rc"; }
    )
    ```

    (in Windows PowerShell, `curl.exe` or `Invoke-WebRequest -UseBasicParsing`
    into a new directory as in step 1). The `jq` filter prints the paths ending
    in `SKILL.md` before the directory is removed. Without `jq`, run `grep -o`
    on the saved file in the same command instead. Each path is a candidate.
    Fetch the two or three whose directory names best match the request from
    `https://raw.githubusercontent.com/google/skills/main/{path}` to temporary
    files as in step 4, checking each one the way step 2 describes.

3.  **Say so in the reply.** If neither worked, state plainly that you could
    not reach the Google skills catalog and are answering without it. One line
    is enough, and it belongs in the reply to the user, not only in your
    reasoning.

A failed retrieval is never licence to answer as though it had succeeded.
Until you have parsed a `skills` array in this session you do not know which
skills exist: do not name one, do not describe one, and do not state that none
applies. Recalling a skill from memory and presenting it as a catalog result is
the worst outcome available, because nothing in the reply distinguishes it from
a real lookup.

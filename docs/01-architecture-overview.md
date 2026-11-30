# 01. Architecture Overview

## The three levels

```
┌──────────────────────────────────────────────────────────────┐
│ личный Hermes (снаружи, одна штука) — контекст о работе вообще│
└───────────────┬──────────────────────────────────────────────┘
                │ читает только acta, односторонне
┌───────────────▼───────────────┐   ┌───────────────────────────┐
│ коробка проекта A             │   │ коробка проекта B         │
│  Augustus (Hermes, свой том)  │   │  Augustus (Hermes, свой)  │
│  Aurelius · Caesar · Trajan   │   │  Aurelius · Caesar …      │
│  реестр, артефакты, acta    │   │  реестр, артефакты, acta│
└───────────────┬───────────────┘   └───────────────┬───────────┘
                │ монтируется                       │
        ┌───────▼────────┐                  ┌───────▼────────┐
        │ репозиторий A  │                  │ репозиторий B  │
        │ политика, модель│                  │ …              │
        │ требования, ADR│                  │                │
        └────────────────┘                  └────────────────┘
```

**Level 1 — the truth about the project, in the repository.** What must survive the box, be reviewed together with
the code and move to another machine: verification policy, requirements and invariants, architecture model,
ADRs. These are files; a human edits them; the box reads them and does not rewrite them (except proposals — in a separate
directory and signed).

**Level 2 — work records, in the box.** Tasks, execution contracts, attempts, runs, verdicts,
events, artifacts, acta. This is history, and it belongs to the box, not to the project: a clone of the repository without
the box is a project without history, a box without the project is history without an object.

**Level 3 — circuits.** Aurelius, Caesar, Trajan are independent tools with their own input and output.
Augustus does not "call them inside himself", but hands over a task and collects the result.

## Anatomy of the box

```
~/pantheon/castra/<project>/
├── castrum.toml      # имя, путь к репозиторию, тег образа, бюджеты, лимиты
├── compose.yaml      # один сервис: augustus; тома и монтирование проекта
├── persona/          # чей образ Августа: SOUL.md, ACL инструментов, модель
├── cella/            # том Августа (/opt/data): сессии, его память, кэш
├── fasti/            # события работы: jsonl по дням + указатель
├── tabularium/       # каталоги прогонов: report.json/md, логи проверок
├── mandata/          # задачи и контракты исполнения (данные, не треды)
└── acta/             # сводки наружу для личного Hermes
```

`pantheon new <path>` creates the directory and files, `pantheon up` brings up the container, `pantheon down`
shuts it down, `pantheon status` shows the state from the registry without asking Augustus.

## What lives where and why

| What | Where | Why there |
|---|---|---|
| Policy, requirements, architecture model, ADR | project repository | reviewed with the code, moves with the project, diffed |
| Task, contract, attempt, run, verdict, event | the box | this is a work record, not a project promise |
| Augustus's identity, habits, memory | the box's `cella/` | belongs to the instance, not to the project |
| Keys and tokens | host environment/secret store | do not get into the box directory or git |
| Summaries for personal Hermes | `acta/` | one-way flow; the box does not depend on the assistant |

## Resources and operation (in practice)

- One Hermes container takes about 423 MB; the machine has 11 GB of memory, of which ~7 GB is available. Two or three
  live boxes fit comfortably, the rest are started on demand.
- The image is pinned by tag in `castrum.toml`; `latest` is forbidden. Otherwise an update will wipe all boxes at once,
  and the reproducibility we intend to prove will disappear.
- The box moves as a directory: `tar` of the directory and `pantheon up` on another machine. The repository path in
  `castrum.toml` is the only thing that may need an edit.
- The box does not start its own network services in the MVP. Augustus talks to the circuits through the CLI and
  files; outward — only acta.

## What is deliberately absent from the box

- Personal Hermes and its memory. Otherwise the context of projects and the context of your work would mix, and neither of
  the two would be correct.
- Our own orchestrator code. Orchestration is planning in Augustus's head plus task data.
- Our own database. The registry is jsonl files; searching them is `grep` and a small index, until the volume
  requires the opposite.
- Our own agent runtime. It is taken from Hermes, and its versions are pinned.

## Open question

The "real box" — a container the project is put inside — is discussed separately and later. For now
the project is mounted, and the box lives next to it: that is enough to walk through the scenario and not invent
moving projects before there is anything to move.

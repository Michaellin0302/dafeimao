<p align="center">
  <img src="docs/screenshots/hero.png" alt="Zhuojiao" width="100%">
</p>

<h1 align="center">Zhuojiao (大肥猫)</h1>

<p align="center">
  A quiet little corner for your workday.
</p>

<p align="center">
  Pure Python stdlib · fully offline · no account · Windows
</p>

<p align="center">
  <a href="https://github.com/UncontrolledMitosis/--ZHUOJIAO--lil-corner-Teams-Greener-5000/releases/latest">Download</a>
  ·
  <a href="README.md">中文</a>
</p>

---

Zhuojiao is a small Windows desktop companion. It combines the things you need
for work — a countdown, notes, todos, a daily mood — with a cat that sits in the
corner and keeps you company, all in one unobtrusive window.

It doesn't ask you to hustle, and it doesn't punish you for missing a day. When
you're busy it collapses into a small label; when you're tired it's just there.

## What it is

- A quiet workday countdown: morning, lunch, afternoon, overtime, compact mode.
- Local notes and todos with reminders, priorities and due dates.
- A daily mood card on the overview page: one face, kept for today only.
- A cat that is happy to see you: pet, play, sleep. It never gets hungry.
- A corner that remembers you: days together, first pat, first good night.

## What it is not

- Not a cloud notes app that requires an account.
- Not a streak-punishing daily-task game.
- Not an Electron or browser-wrapped app.
- It never uploads your notes, todos or usage data.

## Features

- Countdown with separate schedules and a compact label.
- Notes, todos, reminders, optional due dates and priorities.
- Daily mood: pick one face for today; it resets tomorrow.
- Desktop pet with mood and energy, petting, play and sleep. No feeding, no hunger.
- Positive morning line, one-minute micro-break reminder, daily summary.
- Follow system / light / dark / orange / warm paper themes; KaiTi / YaHei fonts.
- Atomic local JSON, `data.bak`, recovery, single instance, portable mode.

## Offline & privacy

- No network, no login, no account, no telemetry, no auto-update.
- All data stays in a local `data.json` (or `data/` in portable mode).
- Bundled external assets are fonts and icons; see `THIRD_PARTY_NOTICES.md`.

## Tech

- Python 3.8+, standard library only; tkinter UI.
- No `pip install`, no Electron, no WebView.
- Windows 10/11 first; DPI awareness, transparent pet and global hotkeys use `ctypes`.
- 52 logic tests + 9 UI smoke tests.

## Status

Current release: `2.1.0-R12` (data format v4). Chinese UI today; English UI planned.

## Support

Zhuojiao is made by an independent author in their spare time, out of interest.

If it brings a little warmth to your workday, you can buy me a coffee. Completely
optional; no features are locked behind it.

<p align="center">
  <img src="docs/support/wechat.png" width="260" alt="WeChat support QR">
</p>

## License

Code is MIT; bundled fonts are OFL-1.1. See `THIRD_PARTY_NOTICES.md`.

# Desk Approver — sleek UI (design)

Approved from the three-screen mockup (sessions list, session detail, approval card).

## Why
The first UI named tools in text, had no way to read a session, and looked rough. You want to glance at the desk and understand what each agent is doing, and approve with confidence.

## Goals
- Real Claude / OpenCode app logos (from the installed app icons) on rows, detail header and approval card.
- Tap a session → detail: what you asked, timestamped steps (last ~12), last reply; back to list.
- Calmer visual language: near-black `#0B0D10`, hairline row separators, Geist / Geist Mono, one accent per meaning (green running/Allow, amber waiting, red error/Deny text, clay rule on Claude's reply).
- Approval card: plain-language title ("Run shell command", "Edit file"…), project · tool caption, monospace preview, Deny as quiet dark button with red text, Allow solid green.
- Rows show relative time for idle/done sessions ("Finished · 2 min ago").

## Non-goals
Scrolling transcript of the whole conversation; replying from the screen; animations beyond LVGL defaults.

## Approaches
1. **Helper keeps a per-session timeline; board asks for it on tap (chosen).** Board RAM stays small, timeline survives board resets, detail stays live while open.
2. Push every event to the board and keep history there — more serial traffic, lost on reset.
3. Send full detail with every sessions update — exceeds the 4 KB line limit quickly.

## Design
- Protocol additions: board → `{"t":"open","id"}`, `{"t":"close"}`; Mac → `{"t":"detail","id","tool","project","state","age","prompt","reply","steps":[{"at":"21:14","text":"Bash · npm test"}]}`. Sessions entries gain `age` (s since last change). While a detail is open, deskd re-sends it whenever that session changes.
- Events gain optional `prompt` (UserPromptSubmit, ≤300 chars) and `reply` (Stop's `last_assistant_message`, ≤600 chars). Detail line kept < 3 KB.
- Logos: crop app icons to the squircle, resize to 28 px and 40 px, convert to LVGL RGB565A8 C arrays (Pillow). Fonts: Geist 14/16/20/24 (+ Medium 16/20), Geist Mono 14 via `lv_font_conv`, ASCII + Latin-1 + `·…→`.
- opencode 2.x shows start/finish states; tool steps only if its events carry them.

## Builder's calls
Exact sizes/spacings, font weights, step text formats, relative-time wording.

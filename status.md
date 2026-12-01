# Status (1 December 2026)

All six build steps are done, plus an in-app model switcher, Spanish/English support throughout,
English translation of the dialogue, and importing your existing writing. Everything is running
on kserv right now (`docker compose ps`).

Tests: 86 backend and 34 frontend, all passing. I also ran these once against the real services
on a throwaway project, which I then deleted: typed brainstorm, a full spoken turn (Spanish speech,
transcription, Spanish reply, read aloud), image generation through the worker, translation, and
the export. Chapter review and import were tested only with mocks; they use the same background
path as translation. The live testing cost about **$0.33** in total.

## Before you start: three things I need from you

1. **Turn on HTTPS so the microphone works on your phone.** Browsers only allow the mic on HTTPS
   (or on localhost). On kserv run:

   ```bash
   sudo tailscale serve --bg 5173
   ```

   Then open **https://kserv.taila7f642.ts.net** on your phone. If Tailscale says HTTPS
   certificates are disabled, turn on MagicDNS and HTTPS in the Tailscale admin console
   (DNS page) and run the command again. Plain `http://kserv:5173` still works for everything
   except voice.
2. **Decide how to merge the branches.** Nothing has been merged into `master` yet: it still sits
   at step 1. The branches are stacked, each built on the one before:
   `step-1-skeleton → step-2-data-model → step-3-brainstorm → step-4-voice (includes model-switcher)
   → step-5-storyboard → step-6-costs-export`. The simplest option is to fast-forward `master` to
   `step-6-costs-export` (`git checkout master && git merge --ff-only step-6-costs-export && git push`),
   or open one pull request per step if you want to review them separately. Tell me which and I'll do it.
3. **Check two prices.** Deepgram does not report what each call costs, so the Usage page computes
   it from prices I set in `.env`: speech-to-text $0.0092/minute and text-to-speech
   $0.030 per 1,000 characters. Compare them with your Deepgram plan and change
   `DEEPGRAM_STT_COST_PER_MINUTE` / `DEEPGRAM_TTS_COST_PER_1K_CHARS` if they differ. OpenRouter
   reports exact costs. Flux reported $0.04 per image, which matches.

## How to bring in what you have already written

1. Get your writing into files the app reads: **.docx, .pdf, .txt or .md**, up to 10 MB each.
   From Google Docs: *File → Download → Microsoft Word (.docx)*. Scanned PDFs (no text layer)
   won't work; the app will tell you.
2. Create the project (Projects tab), open it, and in **Context** tap **Upload notes**. You can
   upload several files at once.
3. Tap **Import all into the story** (or **Import** next to a single file). This opens a session
   where the deep-reasoning model (Opus) reads everything and, after a minute or two, proposes:
   - one proposal for the **story bible**: characters with visual descriptions, places, world
     rules, art style;
   - one proposal **per chapter**, with scenes and, where your text is detailed enough, panels.
     Your Spanish dialogue is copied word for word. Gaps are marked `[TODO: …]`.
4. Read each proposal and **Accept** or **Reject** it. Accepted ones appear in the Outline at once.
5. Ask follow-ups in the same session, by typing or talking ("split chapter 2 in two",
   "Ximena is 25, not 30").

Tips: if your manuscript is long (more than roughly 100,000 words), import it one chapter file at
a time, so the model has room to answer in full. Uploaded files also stay as background the AI
reads in every brainstorm. A full-novel import with Opus costs roughly $0.50–$1.50.

## English and Spanish

- **Talking:** speak English, Spanish, or mix them mid-sentence. Your character and place names
  are sent to Deepgram as hints, so names like *Ximena* or *Tepito* come out right.
- **Replies:** the AI answers in the language you used. Spoken replies use an English voice
  (`aura-2-thalia-en`) or a Spanish one (`aura-2-celeste-es`); both are set in `.env`.
- **The story:** names of people and places are never translated. Character dialogue is written in
  Mexican Spanish. Titles and art descriptions default to English, so image prompts stay accurate.
- **Translating for the English edition:** in the Outline, tap **Translate to English** on a
  chapter. The model writes an English line for every panel with dialogue: names stay Spanish,
  common Mexican words like *güey* or *mija* are kept where readers can follow them, and lines stay
  short enough for the same balloon. Its notes explain tricky choices. Accept per scene; the English
  appears under the Spanish (`EN: …`).
- **Exporting:** pick *Spanish*, *English* or *Spanish + English* before **Download ZIP**. In the
  English export, panels not translated yet are marked `[not translated yet]`.

## How to test each part

Open the app (see the HTTPS step above for voice). A good order:

1. **Projects → New project**, then open it.
2. **Context:** upload a .docx or .pdf of your writing, then **Import** (see above). Accept the
   story bible proposal and one chapter.
3. **Brainstorm (text):** Session tab → type "Propose a scene where Ximena hides in a taco stand".
   You get a reply and a proposal card. Under the messages: the cost of the last reply and of the
   whole session.
4. **Voice:** on the Session page tap **Talk**, then the big button. Allow the microphone.
   - *Push-to-talk:* hold the button while you speak and let go; or tap once to start and once to
     send.
   - *Hands-free:* tick **Hands-free**. It listens, answers out loud, and listens again; a 1.5 s
     pause ends your turn.
   - Every reply has a **🔊 Listen** button.
5. **Storyboard:** from the Outline tap **Storyboard** (or the Studio tab). Pick a panel, then:
   - **Generate** (leave the prompt empty, or tap **Write prompt for me** to see and edit it
     first). Images take about 5–10 seconds.
   - Approve a version and you get a toast with what that panel's images cost.
   - On the next panel tick **Match previous panel**, so the approved image becomes the reference
     for the characters' look and the style.
   - **Edit** a version with an instruction like "que llueva" or "make it dawn".
   - Put your art style in the story bible's style notes ("inked noir, heavy blacks, pink
     accents"); every prompt uses it.
6. **Review:** Outline → **Review** on a chapter. A session opens with "Working on it…"; the review
   and up to five fix proposals arrive within a minute or two, with a cost toast.
7. **Translate:** Outline → **Translate to English** on a chapter (see above).
8. **Models:** the *Models* link at the top right switches each mode between your picks and the
   alternatives (DeepSeek and others).
9. **Usage:** totals by day, task, service, model and session, plus recent calls. Filter by period
   and project.
10. **Export:** at the bottom of the Outline, choose the language, then **Download ZIP**. Open
    `script.html` in a browser; print to PDF for the artist.

If something fails, the error message is shown in the page. The backend log helps too:
`docker compose logs backend worker --tail 50`.

## Things worth knowing

- **Images aren't in the nightly backup.** The backup dumps the database only. Images live in the
  Docker volume `gnovel_media`; I can add them to the backup if you want.
- **Image text:** Flux sometimes paints fake lettering on signs even though prompts ask for blank
  signs. Use **Edit** ("remove the text on the signs") or regenerate.
- **Character consistency:** Flux Kontext takes one reference image. **Match previous panel** uses
  the nearest earlier approved panel. Consistency is good but not perfect; approve a strong first
  panel per scene.
- **DeepSeek models** sometimes reply in the right language without adding proposals. If a mode
  feels lazy, switch back to the Claude default on the Models page.
- **Long tasks** (review, import, translate) run in the background worker: you can leave the
  page. If the worker restarts in the middle of an image, that version is marked failed and you
  can retry.
- **Your database password** is still the default `gnovel`. The database is only reachable inside
  Docker, so it's low risk, but it should change before the move to Hetzner.

## What's next (suggestions)

- Merge to `master` (see above) and tag a version.
- A production build (Caddy or nginx serving the built PWA, HTTPS) for the Hetzner move.
- Editing panels inline in the Outline (today: through proposals or the add forms).
- Lettering preview: speech balloons over approved images, in Spanish or English.

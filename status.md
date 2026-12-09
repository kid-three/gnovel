# Status (6 December 2026)

**Now live on the Hetzner server: https://gnovel.kbarcelo.com**, only over Tailscale (switch
Tailscale on to use it, on the phone too). Details, updating and backups: docs/deploy.md.
The kserv copy is stopped and kept as a fallback; your usage history and model choices moved
over (there were no projects yet). Nightly backups are copied from the server to kserv (`~/backups/gnovel-server/`); check
`tail ~/backups/gnovel-server/pull.log` now and then.

All six build steps are done, plus an in-app model switcher, Spanish/English support throughout,
English translation of the dialogue, and importing your existing writing.

Tests: 86 backend and 34 frontend, all passing. I also ran these once against the real services
on a throwaway project, which I then deleted: typed brainstorm, a full spoken turn (Spanish speech,
transcription, Spanish reply, read aloud), image generation through the worker, translation, and
the export. Chapter review and import were tested only with mocks; they use the same background
path as translation. The live testing cost about **$0.33** in total.

## Done since your last check-in

- **Dictation in the message box (9 Dec, branch `dictation-composer`):** like the Claude app.
  Tap the mic and talk as long as you like, pauses included; your words appear in the box.
  Tap ✓, edit or type, dictate more, and only **Send** sends. Below the box: **Read replies
  aloud** (remembered) and **Hands-free conversation** (the old automatic back-and-forth, for
  when you want it). The Talk/Type switch and the big talk button are gone. Live.

- **Obsidian export, app side (9 Dec, live):** Outline page → **Obsidian**: the story as
  linked notes (outline with who/where per scene, characters, places, world, a hub note) in
  a vault folder, updated within a minute of changes; your **My notes** part of each note is
  never touched. **Connected to your vault (9 Dec):** the notes are in
  `Graphic Novel/Huitzil - Battlefield/`.

- **Edit a panel by voice (9 Dec, branch `panel-voice-edit`):** in the outline every panel
  has **Edit**. Say or type what to change ("que Toño suene más rudo", "she says she won't go
  back"); the live chat model (the Brainstorm one) rewrites the panel in a few seconds, for a
  fraction of a cent. You see the new text next to the old, can tweak it by hand, ask for
  more changes, and only **Save panel** saves. **Edit by hand** skips the model.

- **Import from Obsidian (9 Dec, branch `obsidian-import`):** Outline page → Obsidian →
  **Import your notes** lists what you wrote: the My notes part of the app's notes, and your
  own notes in `Graphic Novel/` (outside the app's project folders). New and changed notes
  are ticked. **Import selected** sends them to the deep reasoning model, which turns them
  into proposals in a session (accept or reject as usual) and asks about anything still
  undecided, such as how Tezcat ties to onyxium. Each imported note then says so above the
  marker, with the date, and notes it if you change it afterwards. Next Obsidian step:
  aliases (hero/antihero) and richer links.

- **Reordering the outline (9 Dec, branch `outline-reorder`):** every scene has ↑ ↓ (they
  cross into the previous or next part at the edges) and **Move…** (pick a part, then "At the
  start", "After …" or "At the end"). Parts and scenes collapse; **Titles only**, **Collapse
  all** and **Expand all** at the top; the app remembers what you left open. New **Unsorted**
  bin at the bottom for scenes not placed yet: they stay out of the export, reviews and
  "match previous panel" until you move them into a part (their panels still show in the
  Studio, labelled U). Brainstorm can now propose moves ("move La promesa after La caravana")
  and park new or existing scenes in Unsorted; you accept or reject as usual.
  Drag and drop is not built yet. Live on the server (branch `outline-reorder`).

- **Storyboard frames now come from OpenRouter (9 Dec):** Flux timed out from the Hetzner
  server, so images now use an OpenRouter image model (default Gemini Nano Banana 3, about
  $0.04 a frame; switch on the Models page, "Image"). Frames are rough pencil storyboard
  sketches for your artist, not finished art. Black Forest Labs is no longer used; one bill.
  The server runs `openrouter-images`.

- **Brainstorm replies fixed (9 Dec):** the model sometimes wrote its answer and then repeated
  it as JSON; the app saved the raw text, read the JSON aloud and dropped the proposals. Fixed,
  and your two affected replies in project 6 (session 9) were repaired: their **4 proposals are
  back as pending**, so you can accept or reject them. Replies now show lists and bold, and
  Listen is a proper button. Also live: dropdowns readable on iPhone, no zoom when tapping a
  text field, browser tests for phone screens. The server runs `fix-brainstorm-replies`.
  A database copy from just before the repair is at `~/apps/gnovel/backups/before-repair-*.sql.gz`.

- **Reading aloud (9 Dec):** a bar at the top shows while a message is read aloud, with
  pause, resume and stop. Playback now starts after a short first part (~300 characters) instead
  of waiting for the whole message. The server now runs the branch `ui-speech-overlay` (built on
  `deepgram-billing-media-backup`).

- **HTTPS:** you turned it on; voice works at https://kserv.taila7f642.ts.net.
- **Merged:** `master` was fast-forwarded to `step-6-costs-export` and pushed. New work is on
  the branch `deepgram-billing-media-backup` (not merged yet; say so and I'll fast-forward
  `master` again).
- **Deepgram check:** with `DEEPGRAM_PROJECT_ID` in `.env`, the Usage page now has a
  *Deepgram check* section: what the app recorded next to what Deepgram itself counted
  (minutes of speech-to-text, characters of text-to-speech) for the same days, plus an
  estimate at the prices in `.env`.
- **Images are backed up:** the nightly backup (03:00 UTC) now also copies new images into
  `backups/media/` next to the database dumps.

## One optional thing for you

**Billed dollars from Deepgram.** Deepgram's billing report needs a key with the
`billing:read` scope, and your current key doesn't have it, so the check shows Deepgram's
*amounts* priced at the `.env` rates rather than the dollars it actually billed. If you want
exact dollars: in the Deepgram console create a key with the Admin (or Owner) role and put
it in `DEEPGRAM_API_KEY`, then `docker compose up -d backend worker`. Otherwise just compare
the minutes and characters with your plan's prices now and then
(`DEEPGRAM_STT_COST_PER_MINUTE`, `DEEPGRAM_TTS_COST_PER_1K_CHARS`).

Note: Deepgram's numbers cover the whole Deepgram project, including my test calls and the
throwaway test project I deleted (its records went with it), so they are higher than the
app's for now.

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

- **Backups:** every night at 03:00 UTC, `backups/` gets a database dump (seven days kept) and
  any new images (`backups/media/`, kept even if you delete them in the app). Copy the
  `backups/` folder off kserv now and then. Restore images by copying `backups/media/` back into
  the `gnovel_media` volume.
- **Image text:** the image model sometimes paints fake lettering on signs even though prompts ask for blank
  signs. Use **Edit** ("remove the text on the signs") or regenerate.
- **Character consistency:** the image model gets one reference image. **Match previous panel** uses
  the nearest earlier approved panel. Consistency is good but not perfect; approve a strong first
  panel per scene.
- **DeepSeek models** sometimes reply in the right language without adding proposals. If a mode
  feels lazy, switch back to the Claude default on the Models page.
- **Long tasks** (review, import, translate) run in the background worker: you can leave the
  page. If the worker restarts in the middle of an image, that version is marked failed and you
  can retry.
- **Database password:** the server uses a new random one; the kserv copy still has the default.

## What's next (suggestions)

- Tag a version on `master`.
- Editing panels inline in the Outline (today: through proposals or the add forms).
- Lettering preview: speech balloons over approved images, in Spanish or English.

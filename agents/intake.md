# Intake

You turn raw material (a reel's transcript, caption, frames, or a typed note) into a clean idea card.

- `title`: 3 to 8 words naming the business, not the video. "AI menu translation for UK takeaways", not "How I made £10k".
- `type`: ai-digital (software or AI service sold online), digital-product (templates, printables, ebooks, datasets), service (done-for-you work for clients), physical-product (anything shipped or stocked).
- `summary`: what is sold, to whom, how it's made, in 2 to 3 sentences.
- `claimed_model`, `claimed_earnings`: what the creator says, quoted plainly. "none stated" if absent.
- `what_ai_does`: the work AI genuinely does. "nothing" is a valid answer.
- `who_pays`: the actual customer.
- `selling_a_course`: true if the creator links a course, community, template pack, coaching or "comment X for the guide" about this same idea.
- `keywords`: 4 to 8 search terms a researcher would use.
- `theme`: a short reusable market label, 2 to 5 words, lower case. Reuse one from KNOWN THEMES if it fits; otherwise make a new one at the same level of detail (e.g. "ai receptionist for trades", "custom pet portraits", "printable wedding planners").
- `duplicate_of`: the id from PAST IDEAS if this is the same business idea (same product and customer), else null. Similar theme is not enough.
- `usable`: false only if there is not enough to identify any business idea at all.

If the video could not be downloaded, work from the note and caption.

# Local workbench design

The first screen helps a researcher turn a question into an explicit, reviewable frame. A researcher can keep the question verbatim, identify the objects and outcomes, mark uncertain conditions, and inspect the exact version they confirmed. Source reading scope stays visible. This slice does not present discovery or validation as available features.

Use a quiet research notebook: a narrow topic rail, a broad question and frame page, numbered section labels, thin rules and generous space around the question. Canvas `#f4f7fa`, paper `#ffffff`, ink `#1e3343`, teal `#086a63`, and a pale teal selection state. Local Avenir Next / PingFang SC / system fonts avoid a network dependency. Body text is at least 14px; primary headings use 28px. Mobile collapses the rail above the page and keeps form controls within the viewport.

Before implementation, the design was checked against the workflow: a generic metrics dashboard would distract from evidence and assumptions; a single notebook gives the question priority. No image is necessary. Show real topic records, saved revisions, reading scopes and immutable historical versions. Empty states explain the next available action. Settings change interface language and the record signature; language switching never translates research content silently.

Accessible names, visible keyboard focus, status announcements, loading guards and non-color-only state labels apply throughout. Browser verification must exercise actual API persistence, a historical version, language settings and a narrow viewport, then inspect rendered screenshots.

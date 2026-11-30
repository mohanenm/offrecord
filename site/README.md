# site/

The project website, served by GitHub Pages at https://mohanenm.github.io/offrecord/ from this
folder (`.github/workflows/pages.yml`). Plain HTML and CSS, no build step, nothing loaded from
anywhere else.

| File | What |
| --- | --- |
| `index.html` | The page |
| `404.html` | Served by Pages for any missing path, so its links are absolute (`/offrecord/...`) |
| `style.css` | All styles, for both pages |
| `site.js` | Copy buttons and the Exhibit A replay; optional |
| `nojs.css` | Shows Exhibit A's output when JavaScript is off |
| `fonts/` | Courier Prime and Source Serif 4, Latin subsets, SIL Open Font License 1.1 (licences alongside) |
| `favicon.svg`, `apple-touch-icon.png`, `og.png` | Icons and the social preview image |

The design has one idea: the page is a court transcript. Line numbers in a ruled margin,
typewriter display type, ink redaction bars, and one red that means "a person should look at
this". The site deliberately ignores the system dark mode: it is a printed page.

Exhibit A and Exhibit B are real output. To regenerate them after a change to the detectors,
write a transcript with invented people only, run it with a throwaway `HOME` (so no personal
config or deny-list is used), and copy the output in:

```sh
export HOME=$(mktemp -d)
offrecord keygen
offrecord redact call.txt --compress none --output-format original --mapping-out m.ormap
offrecord redact call.txt --mapping-in m.ormap
offrecord restore answer.txt --assume-mapping --mapping m.ormap
```

Update the version and commit named under Exhibit B when you do. The fonts were subset with
`pyftsubset` (fonttools) to Basic Latin, Latin-1 and common punctuation; Source Serif 4 was
instanced at weights 400 and 600, optical size 18.

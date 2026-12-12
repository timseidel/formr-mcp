# Surveys: JSON authoring and item types

How to write inline `survey_data` and which item types exist.

## Survey JSON Authoring

Surveys can be embedded directly in a run structure via the `survey_data`
field on a Survey unit, instead of uploading a separate spreadsheet. The
`survey_data` field is a JSON object containing the survey name, items,
and settings.

### Structure

```json
{
    "type": "Survey",
    "position": 10,
    "description": "demographics survey",
    "survey_data": {
        "name": "demographics",
        "items": [ ... ],
        "settings": { ... }
    }
}
```

### Items Array

Each item in `items` is a JSON object with these fields:

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `type` | **Yes** | string | Item type (see *Item types* below) |
| `name` | **Yes** | string | Variable name. Alphanumeric + underscore, must start with a letter. |
| `label` | **Yes** | string | Question text / display text. Supports HTML. |
| `optional` | No | int | `0` = required, `1` = optional. Default `0`. |
| `class` | No | string | Space-separated CSS class names. |
| `showif` | No | string | R expression controlling visibility (e.g. `age >= 18`). |
| `value` | No | string | Pre-set value, R expression, or `sticky` (remembers last value). |
| `choice_list` | No | string/null | Reference to a named choice list (from `choices` on another item). |
| `type_options` | No | string/null | Type-specific options (min,max,step, auto, maxlength, etc.). |
| `choices` | No | object | Inline choices `{"value": "label"}` (see below). |
| `block_order` | No | string | Block ordering field for randomization. |
| `item_order` | No | int | Display order (1-indexed, sequential). |
| `label_parsed` | No | string/null | HTML-parsed version of label. Set equal to `label` when creating; can be `null`. |

### Choices

Choices can be specified in two formats:

**Object format** (preferred):
```json
{
    "type": "mc",
    "name": "favorite_color",
    "label": "What's your favorite?",
    "choices": {
        "red": "Red",
        "blue": "Blue",
        "green": "Green"
    }
}
```

Always write `choices` as an object: its keys are the values stored as answers. A JSON
array is refused before upload: formr would store it with the values 0, 1, … (not the
labels), and a `range` slider would show its labels on the wrong side. For `range` and
`rating_button`, `{"1": "left label", "2": "right label"}`.

When using `choice_list` instead of inline `choices`, reference another item's
name or a shared list name:
```json
{
    "type": "mc",
    "name": "item1",
    "label": "First item",
    "choice_list": "likert5",
    "choices": {
        "1": "Strongly disagree",
        "2": "Disagree",
        "3": "Neutral",
        "4": "Agree",
        "5": "Strongly agree"
    }
},
{
    "type": "mc",
    "name": "item2",
    "label": "Second item",
    "choice_list": "likert5"
}
```

### Type Options

In JSON, `type_options` is always a **separate string field**. Unlike the
spreadsheet format, you do NOT append options to the type string:

| Spreadsheet | JSON equivalent |
|-------------|-----------------|
| `number 1,100,1` | `"type": "number", "type_options": "1,100,1"` |
| `text 100` | `"type": "text", "type_options": "100"` |
| `submit auto` | `"type": "submit", "type_options": "auto"` |

### Optional Flag

In JSON, `optional` is an integer:
- `0` or absent = required
- `1` = optional
- (The spreadsheet `*` and `!` conventions do not apply to JSON.)

### Page Breaks

Same as spreadsheets: a `submit` item creates a page break. Items before it
are rendered as one page. Multiple `submit` items = multi-page survey.

```json
{"type": "submit", "name": "page1", "label": "Continue"}
```

**Do not use Custom Paging.** The `use_paging` and `page_items` settings are
legacy features that are no longer supported. Always use `submit` items to
create page breaks.

### Settings Object

The `settings` object (optional) controls survey behavior:

```json
"settings": {
    "maximum_number_displayed": 0,
    "displayed_percentage_maximum": 100,
    "add_percentage_points": 0,
    "enable_instant_validation": 0,
    "expire_after": 0,
    "google_file_id": null,
    "unlinked": 0,
    "expire_invitation_after": 0,
    "expire_invitation_grace": 0,
    "hide_results": 0
}
```

Most settings default to `0`/`false`. The key ones:
- `enable_instant_validation` — validate on blur (1) or on submit (0)
- `add_percentage_points` — show progress bar (%)
- `displayed_percentage_maximum` — progress bar max
- `unlinked` — allow anonymous (unlinked) sessions
- `hide_results` — hide results from participants

**Forbidden settings:**
- `use_paging` — Do NOT set this to 1. Custom Paging is a legacy feature that is no longer supported. Use `submit` items in the item list to create page breaks instead.
- `page_items` — Do NOT use. This is part of the legacy Custom Paging feature. Use `submit` items to create page breaks.
- `use_material_design` — Do NOT set this to 1. Material Design is a legacy theme that is not supported. Use `custom_css` to style the survey instead.

### Full Example

```json
{
    "type": "Survey",
    "description": "welcome and consent",
    "position": 10,
    "special": "",
    "survey_data": {
        "name": "welcome",
        "items": [
            {
                "type": "note",
                "name": "note_welcome",
                "label": "<h1>Welcome!</h1>",
                "optional": 1,
                "class": "label_align_center",
                "showif": "",
                "value": "",
                "block_order": "",
                "item_order": 1
            },
            {
                "type": "mc_button",
                "name": "consent",
                "label": "Do you consent?",
                "optional": 0,
                "class": "",
                "showif": "",
                "value": "",
                "choice_list": null,
                "type_options": null,
                "block_order": "",
                "item_order": 2,
                "choices": {
                    "1": "Yes",
                    "2": "No"
                }
            },
            {
                "type": "number",
                "name": "age",
                "label": "How old are you?",
                "optional": 0,
                "class": "",
                "showif": "consent == 1",
                "value": "",
                "choice_list": null,
                "type_options": "0,120,1",
                "block_order": "",
                "item_order": 3
            },
            {
                "type": "submit",
                "name": "page1",
                "label": "Continue",
                "optional": 0,
                "class": "",
                "showif": "",
                "value": "",
                "choice_list": null,
                "type_options": null,
                "block_order": "",
                "item_order": 4
            }
        ],
        "settings": {
            "maximum_number_displayed": 0,
            "displayed_percentage_maximum": 100,
            "add_percentage_points": 1,
            "enable_instant_validation": 0,
            "expire_after": 0,
            "google_file_id": null,
            "unlinked": 0,
            "expire_invitation_after": 0,
            "expire_invitation_grace": 0,
            "hide_results": 0
        }
    }
}
```

### CSS Classes

Use the `class` field for layout control (same as spreadsheet):

| Class | Effect |
|-------|--------|
| `clear` | New line before this item |
| `right150` | Float right, 150px wide |
| `align_horizontally` | Display items side by side |
| `label_as_placeholder` | Use label as input placeholder text |
| `hide_label` | Hide the label, show only input |
| `label_align_center` | Center-align the label |
| `answer_align_center` | Center-align answer options |
| `mc_vertical` | Stack MC options vertically |
| `mc_width80` | Set MC item width to 80% |
| `right_offset100` | Right offset 100px |
| `space_bottom_30` | Bottom margin 30px |
| `hidden` | Visually hidden (useful for auto-submit) |

### Key Differences from Spreadsheet Authoring

1. No choices sheet — inline `choices` or `choice_list` references instead
2. No `choice1..choice12` columns — use `choices` object instead
3. `type_options` is a separate field, not appended to the type string
4. `optional` is `0`/`1` integer, not `*`/`!`
5. `label_parsed` should mirror `label` or be `null`
6. Items use `item_order` (int) instead of spreadsheet row `order`
7. No separate Google Sheets import — JSON is uploaded as part of the run structure

## Survey Item Types

Items are the building blocks of a survey. In a run structure's `survey_data`,
each item is a JSON object in the `items` array.

**Choices quick reference:**
- **Required** — items that show a list of options (radio, dropdown, checkbox group, slider, weekday picker, heading)
- **Forbidden** — items that collect free-form input, binary checkboxes, dates, files, or computed values
- **Optional** — `select_or_add_multiple` (can work with inline choices or without), `sex` (auto-set to Male/Female if absent)

### JSON vs Spreadsheet

When authoring items as JSON (via `survey_data`), these differences apply:

| Aspect | Spreadsheet | JSON |
|--------|-------------|------|
| `type` + options | Inline: `number 1,100,1` | Separate: `"type":"number"`, `"type_options":"1,100,1"` |
| `optional` | `*` = optional, `!` = force-required, empty = required | `1` = optional, `0`/absent = required |
| Inline choices | `choice1..choice12` columns | `choices` object: `{"cat":"Cat","dog":"Dog"}` |
| Choices sheet | Separate "choices" sheet | Not needed — inline `choices` or `choice_list` reference |
| Item order | `order` column (auto-assigned) | `item_order` field (int, 1-indexed) |
| `class` | Column in spreadsheet | Same field, same CSS values |
| `label_parsed` | Not applicable (no equivalent) | Set equal to `label`, or `null` |

### Common fields (every item type)

| JSON Field | Required | Description |
|------------|----------|-------------|
| `name` | **Yes** | Variable name. Alphanumeric + underscore, must start with a letter. |
| `type` | **Yes** | The item type string (see tables below). |
| `label` | No | Question text / display text. Supports HTML. |
| `optional` | No | `1` = optional, `0` or absent = required. |
| `class` | No | Space-separated CSS class names for styling. |
| `showif` | No | R expression controlling visibility (e.g. `age >= 18`). |
| `value` | No | Pre-set value, R expression, or `sticky` (remembers last value). |
| `choice_list` | No | Reference to a named choice list defined by another item. |
| `choices` | No | Inline choices as object `{"key":"Label"}`. |
| `type_options` | No | Type-specific options (min, max, step, auto, maxlength, etc.). |
| `item_order` | No | Integer display order (1-indexed). |
| `block_order` | No | Block ordering field for randomization. |
| `label_parsed` | No | HTML-parsed label. Set equal to `label` or `null`. |

### Display / Layout

| Type | Stores | Choices | Description |
|------|--------|---------|-------------|
| `note` | no storage | Forbidden | Markdown info text, full width. Always optional. Never saved. |
| `note_iframe` | no storage | Forbidden | Like `note` but renders R Markdown via iframe (OpenCPU knits the label). |
| `block` | no storage | Forbidden | Blocks progress until condition met. Rendered as danger alert. |
| `submit` | no storage | Forbidden | Submit/pagination button. `type_options` = auto-submit timeout (ms) or `auto`. |

### Simple Input

| Type | MySQL type | Choices | type_options | Description |
|------|-----------|---------|--------------|-------------|
| `text` | TEXT | Forbidden | maxlength or regex pattern | Single-line text. |
| `textarea` | MEDIUMTEXT | Forbidden | maxlength or regex pattern | Multi-line text. |
| `number` | INT UNSIGNED | Forbidden | `min,max,step` (default `0,10000000,1`) | Numeric input. Step `any` = decimals. |
| `letters` | TEXT | Forbidden | maxlength | Letters only (A-Za-z + basic punctuation). |
| `email` | VARCHAR(255) | Forbidden | — | Email with server-side validation. |
| `url` | VARCHAR(255) | Forbidden | — | URL with validation. |
| `tel` | VARCHAR(100) | Forbidden | — | Telephone (no validation pattern). |
| `cc` | VARCHAR(255) | Forbidden | — | Credit card with Luhn validation. |
| `blank` | TEXT | Forbidden | — | Only label text, no input field. Can still store a value. |

### Date / Time

All accept `min,max` in type_options (e.g. `2013-01-01,2014-01-01`, `-2years,now`). Choices: **Forbidden**.

| Type | MySQL | Format | Description |
|------|-------|--------|-------------|
| `date` | DATE | Y-m-d | Date picker. |
| `datetime` | DATETIME | Y-m-d\\TH:i | Date + time. |
| `datetime-local` | DATETIME | Y-m-d\\TH:i | Local date + time (no timezone). |
| `time` | TIME | H:i | Time picker. |
| `month` | DATE | Y-m | Month + year. |
| `week` | VARCHAR(9) | Y-mW | Week + year. |
| `year` | YEAR | Y | Year. |
| `yearmonth` | DATE | Y-m-01 | Year + month (stored as 1st of month). |

### Choice / Multiple Choice

| Type | MySQL | Widget | Choices | Description |
|------|-------|--------|---------|-------------|
| `mc` | TINYINT UNSIGNED | Radio buttons | **Required** | Choose one. Values stored as index number. |
| `mc_button` | TINYINT UNSIGNED | Button group (single) | **Required** | Like `mc` but rendered as large buttons. |
| `mc_multiple` | VARCHAR(40) | Checkboxes | **Required** | Choose many. Stored comma-separated. Always optional by default. |
| `mc_multiple_button` | VARCHAR(40) | Button group (multi) | **Required** | Like `mc_multiple` with toggle buttons. |
| `mc_heading` | no storage | Column header | **Required** | Displays choices as column headings. Not stored. |
| `check` | TINYINT UNSIGNED | Single checkbox | Forbidden | Yes/no (0 or 1). Does NOT use choices. |
| `check_button` | TINYINT UNSIGNED | Single toggle button | Forbidden | Like `check` but large toggle. |
| `choose_two_weekdays` | VARCHAR(40) | Special checkboxes | **Required** | Select exactly two weekdays. Must provide 5 choices (Mon–Fri). |

### Dropdown / Select

| Type | MySQL | Choices | Description |
|------|-------|---------|-------------|
| `select_one` | TEXT | **Required** | Dropdown, choose one. |
| `select_multiple` | VARCHAR(40) | **Required** | Multi-select dropdown. Values comma-separated. |
| `select_or_add_one` | TEXT | **Required** | Dropdown + custom option (Select2). `type_options`: `maxType` (max input length). |
| `select_or_add_multiple` | TEXT | Optional | Multi-select + add custom. `type_options`: `maxType,maxChoose`. Newline-separated. |
| `timezone` | VARCHAR(255) | Forbidden | All IANA timezones. Auto-detects browser timezone. |

### Slider / Scale

| Type | MySQL | Choices | type_options | Description |
|------|-------|---------|--------------|-------------|
| `range` | INT UNSIGNED | **Required** | `min,max,step` (0,100,1) | Slider. `choice1` = left label, `choice2` = right label. Value hidden. |
| `range_ticks` | INT UNSIGNED | Optional | `min,max,step` (0,100,1) | Slider with tick marks + tooltip. Ticks are generated from `type_options`; choices are not needed. |
| `rating_button` | SMALLINT | Optional | `min,max,step` (1,5,1) | Numbered buttons. Choices are generated from the range; `choice1` = left label, `choice2` = right label if given. |
| `sex` | TINYINT UNSIGNED | Optional | — | Male/female buttons. 1 = male, 2 = female. Choices auto-set if absent. |

### Hidden / Automatic (no user input)

All choices: **Forbidden**.

| Type | MySQL | type_options | Description |
|------|-------|--------------|-------------|
| `calculate` | MEDIUMTEXT | — | Executes R expression from `value`, stores result. |
| `hidden` | MEDIUMTEXT | — | Hidden input with preset `value`. Always optional. |
| `get` | TEXT | Query param name | Captures URL query string value (default: `referred_by`). |
| `server` | TEXT | $_SERVER key | Captures server variable (default: `HTTP_USER_AGENT`). |
| `browser` | TEXT | — | Alias for `server`. |
| `ip` | VARCHAR(46) | — | Stores participant's IP address. |
| `referrer` | TEXT | — | Stores last outside referrer URL. |
| `random` | INT UNSIGNED | `min,max` (0,1) | Generates random integer via `mt_rand()`. |

### File Upload

All accept optional `type_options` = max file size in MB. Choices: **Forbidden**.

| Type | Default accept | Description |
|------|----------------|-------------|
| `file` | image, video, audio, text, PDF | General file upload. Embeds as img/audio/video or link. |
| `image` | images + `capture=camera` | Image upload. Triggers camera on mobile. |
| `audio` | audio + `capture=microphone` | Audio upload. Uses microphone. |
| `video` | video + `capture=camcorder` | Video upload. Triggers camcorder. |

### Other

Choices: **Forbidden**.

| Type | MySQL | Description |
|------|-------|-------------|
| `geopoint` | TEXT | GPS coordinates via browser geolocation API. Read-only. |
| `color` | CHAR(7) | Color picker. Validates `#RRGGBB`. |

### PWA Family

| Type | MySQL | Choices | Description |
|------|-------|---------|-------------|
| `request_phone` | VARCHAR(20) | Forbidden | Detects mobile vs desktop. Shows QR code for phone transition. |
| `add_to_home_screen` | VARCHAR(20) | **Required** | Button to add PWA to home screen. |
| `push_notification` | TEXT | **Required** | Button to request push permission. Stores subscription JSON. |
| `request_cookie` | VARCHAR(20) | **Required** | Button for functional cookie consent. |

### Type Options (spreadsheet → JSON mapping)

In JSON, `type_options` is always a separate string field. When reading data
exported from spreadsheets, the type string may include inline options:

| Spreadsheet type column | JSON equivalent |
|------------------------|-----------------|
| `number 1,100,1` | `"type": "number", "type_options": "1,100,1"` |
| `text 100` | `"type": "text", "type_options": "100"` |
| `mc agreement` | `"type": "mc", "choice_list": "agreement"` |
| `submit auto` | `"type": "submit", "type_options": "auto"` |

When authoring JSON directly, always use the separate `type_options` and
`choice_list` fields — never embed options in the `type` string.

### Choice Lists

In JSON, define choices inline via the `choices` field (an object of value: label)
or reference another item's choices via `choice_list`. There is no separate
choices sheet — the `choices` field on any item serves as the definition.

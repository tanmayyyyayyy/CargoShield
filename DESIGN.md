# CargoShield Design System

## Product surface

CargoShield is an operational workspace for cold-chain logistics teams. The interface should make cargo state, uncertainty, and the next action easy to scan during active dispatch. The current telemetry and outcome values are simulated and should stay visibly identified as such.

## Visual direction

Container markings: practical freight identity marks translated into a precise web interface. The mark is a faceted cargo seal with a check, paired with durable label colors, clear system typography, and strict information hierarchy. The system keeps familiar web navigation and controls; it does not turn the app into a literal cargo terminal.

## Color tokens

| Token | Value | Use |
| --- | --- | --- |
| Freight ink | `#17262B` | Navigation, primary text, strong surfaces |
| Label stock | `#F3EEE3` | Auth forms and primary work surfaces |
| Route ground | `#E8E5DC` | Page background |
| Enamel yellow | `#E2B53D` | Brand mark and selected navigation |
| Cargo red | `#BD4E3D` | Primary submit and critical status |
| Seal teal | `#347F78` | Stable state, success, secondary action |
| Rule grey | `#C9C5BB` | Borders and dividers |
| Muted ink | `#5D6965` | Supporting text |

Warning and critical colors retain semantic meaning. Never use brand yellow as an alert without a warning label.

## Typography and data

- Use the platform UI sans stack for interface text; use tabular numerals or monospace only for shipment IDs, units, and measured values.
- Use sentence case for navigation and controls. Shipment marks may use uppercase IDs with separated characters.
- Keep display copy compact and concrete; keep body copy at readable contrast and line length.

## Components and interaction

- Prefer squared 3–4px corners for controls and work surfaces; reserve larger radii for map geometry only.
- Use full borders and restrained offset shadows to distinguish surfaces. Avoid gradients, glass effects, and decorative card nesting.
- Buttons, tabs, selects, and inputs remain standard accessible web controls with visible focus, disabled, loading, error, and success states.
- Motion is limited to meaningful state changes and respects reduced-motion preferences.
- Account creation offers a language selector and browser voice preview. The voice preview uses the chosen locale, can be stopped, and does not request microphone access.

## Responsive behavior

- Desktop account entry uses a two-column value statement and account form.
- Tablet and mobile stack the value statement and form; keep language and voice controls together and allow all fields to fit the viewport without horizontal scrolling.
- The dispatch shell retains its navigation and core state before optional analysis details.

# Climate Schedule Preview

A phone-friendly Home Assistant card and custom integration for planning two independent thermostat schedules. Drag time boundaries, save seasonal presets, and try weather-based Away rules. Each window supports Heat, Cool, or Heat/Cool in °F.

**Simulation only.** This release uses a simulated clock, example thermostats, and sample presence and weather inputs. It never commands equipment or changes existing automations. Leave your normal thermostat controls running.

## Install in Home Assistant

1. Add [wdenton2/ha-climate-schedule](https://github.com/wdenton2/ha-climate-schedule) as a custom repository in HACS or Marketplace. Choose **Integration** and download the release. The dashboard card is bundled with the integration.
2. When convenient, restart Home Assistant Core. Go to **Settings → Devices & services → Add integration** and select **Climate Schedule Preview**.
3. Register `/climate_schedule_preview/card.js?v=0.1.0` as a JavaScript module in dashboard resources. Update the version in the URL after upgrading.
4. In a test dashboard, add a manual card with the configuration below. Sign in as an administrator to use the preview.

```yaml
type: custom:climate-schedule-card
```

The integration stores simulated schedules locally in Home Assistant. It does not create a helper for each time or temperature. The standalone demo has a separate store.

Manual installation is also possible by copying `custom_components/climate_schedule` into the Home Assistant configuration folder under `custom_components/`, then continuing from step 2. To remove the preview, remove the test card and its resource, remove the integration entry, uninstall the downloaded files, and restart Core when convenient.

## Run locally

With Python 3.10 or newer, run `python3 preview.py`, then open [the local preview](http://127.0.0.1:8787/). It listens only on loopback. The example data is saved to `.preview/schedule.json` after the first edit. Use `PORT=8790 PREVIEW_NAME=alternate python3 preview.py` for an independent example.

- **Daily** — Switch floors, drag timeline handles in five-minute increments or tap a row to set an exact minute. Keyboard users can use left and right on a handle. A window continues until the next start, including through midnight. Choose Heat/Cool, Heat or Cool separately for every window on each floor. The editor shows only relevant targets and retains inactive values for later use. The switch pauses both schedules.
- **Presets** — Select a preset to inspect its window counts. Edit or duplicate to change a schedule. Creating a preset starts with an all-day window per floor. Editing an active preset changes the running simulation. Inactive edits stay separate until activation.
- **Away** — Every range includes its lower boundary and excludes its upper boundary. Edit a starting temperature to move the shared boundary. The first range covers all colder temperatures. Each range has its own Heat/Cool, Heat or Cool mode. On departure, both floors use the matching range’s mode and targets regardless of season. On return, each floor resumes the mode and targets for its current window.
- **Simulate** — Set the clock, two people's locations, and station temperature or availability. Time stays fixed between actions. A move to an earlier time advances across midnight. The sliders beside each floor at the bottom simulate a manual hold, Off, or Resume.

## Apply a named window

Use **Apply window** in the simulation panel. Choose a thermostat, then any preset and one of its windows for that floor. The dialog shows the applicable temperatures, when the override will end, and an expandable automation YAML example.

The installed integration registers the following action. It updates the simulation only.

```yaml
action: climate_schedule.apply_window
data:
  thermostat: downstairs
  preset: "Summer"
  window: "Morning"
```

- Use `upstairs` or `downstairs` for a single thermostat. Each call takes its mode and targets from that floor in the named preset at the time of the call. The other floor and the active preset stay unchanged.
- The override runs through weather and occupancy changes, including Away. At the **next window start on that floor in the active preset**, it releases even if the same temperatures repeat. The current Away rule applies if appropriate. Otherwise, the floor returns to the daily schedule.
- A later call replaces the previous override for that floor. Use the floor's adjustment control and **Resume** to release it early. Pausing the scheduler or switching the active preset clears overrides. The action requires an enabled scheduler.
- The card filters windows by preset and floor. The Home Assistant action description offers all saved names. At runtime the combination must resolve to exactly one window on that floor. Names ignore case and surrounding spaces. Missing or ambiguous matches fail without applying changes. Update automations if you rename presets or windows.
- The standalone editor and the optional integration have separate preview stores. Test with the integration's own presets once installed. The preview uses a simulated clock, so use **Simulate** to advance through the next window.

## Scenarios to try

1. At 9:30 PM, compare Upstairs (Sleep) with Downstairs (Evening). Change the time to 1 AM to see both use Sleep.
2. Give Downstairs a manual adjustment, then set both people to Work or Away. Departure cancels the hold. Set one person to Home to return both floors to the current window.
3. While away, set 38°F, then 40°F. The lower range holds until 41°F. Coming back down, it holds the upper range until 39°F. Mark the station offline to use the daily schedules.
4. Duplicate Spring, rename it, and adjust windows on each floor. Preview the changes, then activate the copy in Presets.

## Existing schedules

Older previews load each preset’s mode into all of that preset’s windows. Existing Away ranges inherit the previously active preset’s mode once. Subsequent seasonal changes leave their modes alone. The next successful edit persists the conversion.

## Simulation choices

- A missing or uncertain location prevents or ends Away. A missing station reading falls back to the normal schedule. A recovered reading selects a fresh range.
- A manual temperature hold lasts until the next changed target on its floor. Off lasts until the next window or occupancy change. Preset activation and scheduler enable/disable clear holds on both floors. A change in the effective mode clears a temperature hold on the affected floor only.
- The sample targets and provisional 40–95°F editor limits are for preview only. In Heat/Cool, the preview enforces heat below cool. Thermostat-specific ranges, increments and minimum separation still need verification.
- The simulated clock, holds, current Away range and configuration persist together. When two tabs edit concurrently, the older revision must be reloaded.

## Checks

- Run `python3 -m unittest discover -s tests -v` for the engine.
- With Google Chrome and playwright-core available to Node, run `node tests/browser.cjs`. It starts an isolated temporary server and writes screenshots and a separate test state under `.preview/`.

## Material You

The dashboard card inherits the [Material You theme](https://github.com/Nerwyn/material-you-theme) CSS variables from Home Assistant. [Material You Utilities](https://github.com/Nerwyn/material-you-utilities) can change the palette without the card reading the seed color or subscribing to a separate entity. Use the theme at the profile level for the companion module. Standard Home Assistant variables and the standalone colors serve as fallbacks.

The timeline and window icons share Material color pairs. Heat and cool use the theme’s semantic orange and blue mixed with the surface text color. The HA dark-mode flag also controls native input styling. No card-specific color configuration is needed.

The local preview has no Home Assistant profile. The browser suite mounts the same card with a simulated HA host and checks representative Material light and dark palettes, input colors, icon foregrounds, target contrast and live palette updates while an edit is in progress. It saves screenshots under `.preview/material-*.png`. Check your own theme in a test dashboard before relying on a particular palette.

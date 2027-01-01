# Requirements Document

## Introduction

The Agent runs a small status page on 127.0.0.1. Today it is read-only and auto-refreshes every 2 seconds. Users must edit `agent.ini` by hand, and the pairing code is easy to miss. This feature reworks the page into a local web app where a user can:

- edit every `agent.ini` setting through labeled, validated form fields, and
- pair the Agent through guided steps on the page, instead of reading the code from the terminal.

Pairing itself is unchanged. The user still sends `/pair CODE` to the bot in Telegram or Discord. No Hub or protocol change is part of this feature.

Assumptions: saving settings applies them by restarting the Agent's plug, pump, camera and hub connection in-process, without exiting the program. Changing the UI port takes effect on the next start.

## Glossary

- **Agent**: The pump-o-matic program that runs on the user's computer, controls the plug and camera, and connects to the Hub.
- **Hub**: The hosted server that the Agent connects to and that runs the chat bots.
- **Web_UI**: The page and JSON endpoints the Agent serves on 127.0.0.1.
- **Settings_File**: The `agent.ini` file read by the Agent.
- **Settings_Form**: The part of the Web_UI where users view and edit settings.
- **Settings_Validator**: The code that checks a set of settings and reports errors per field. It applies the same rules as startup loading.
- **Secret_Field**: A setting holding a credential: `PLUG.password` and `PLUG.local_key`.
- **Pairing_Panel**: The part of the Web_UI that guides the user through pairing.
- **Pairing_Code**: The single-use code the Hub issues to an unpaired Agent. It expires after 10 minutes.
- **Token_Store**: The `agent-state.json` file holding the device token issued at pairing.
- **Reload**: Stopping the current plug, pump, camera and Hub connection, then starting them again from saved settings, without exiting the Agent process.
- **Bot**: The Hub's Telegram or Discord bot that accepts `/pair CODE`.

## Requirements

### Requirement 1: Rework the Web_UI as a multi-section page

**User Story:** As an agent operator, I want a clear, organized local page, so that I can see state and change things without reading logs or editing files.

#### Acceptance Criteria

1. THE Web_UI SHALL provide separate Status, Pairing and Settings sections reachable from one page.
2. THE Web_UI SHALL show the Agent name, Hub connection state, pairing state and owner on the Status section.
3. WHERE a plug driver is configured, THE Web_UI SHALL show plug state, pause state, queue length and the pump detail text on the Status section.
4. THE Web_UI SHALL show the recent activity log on the Status section.
5. WHEN the Agent status changes, THE Web_UI SHALL update the displayed status within 3 seconds without a full page reload.
6. THE Web_UI SHALL serve every page asset from the Agent itself without loading resources from external hosts.
7. THE Web_UI SHALL remain usable at viewport widths from 360 px to 1920 px.
8. THE Web_UI SHALL keep the existing `/status.json` endpoint and its current fields.

### Requirement 2: View current settings

**User Story:** As an agent operator, I want to see all my current settings in one form, so that I know how the Agent is configured.

#### Acceptance Criteria

1. THE Settings_Form SHALL show one field for every setting in the HUB, PLUG, PUMP, WEBCAM and UI sections of the Settings_File.
2. THE Settings_Form SHALL group fields under the same section names as the Settings_File.
3. THE Settings_Form SHALL give each field a plain-language label and a short help text based on the comment in the default Settings_File.
4. THE Settings_Form SHALL present driver settings (`PLUG.driver`, `WEBCAM.driver`) as a choice among their allowed values.
5. WHILE `PLUG.driver` is not `kasa`, THE Settings_Form SHALL hide the Kasa-only fields.
6. WHILE `PLUG.driver` is not `tuya`, THE Settings_Form SHALL hide the Tuya-only fields.
7. WHILE `PLUG.driver` is `none` or `stub`, THE Settings_Form SHALL hide the plug IP field.
8. THE Settings_Form SHALL show `PUMP.buttons` as an editable list of durations in seconds.

### Requirement 3: Validate settings while editing

**User Story:** As an agent operator, I want mistakes flagged next to the field, so that I can fix them before saving.

#### Acceptance Criteria

1. WHEN the user changes a field value, THE Settings_Form SHALL show any validation error for that field within 1 second.
2. THE Settings_Validator SHALL apply the same rules that `load_settings` applies at startup, including:
   - allowed driver values;
   - `HUB.url` starting with `ws://` or `wss://`;
   - numeric minimums;
   - each button being greater than 0 and at most `PUMP.max_seconds`;
   - Kasa username and password both set or both blank;
   - Tuya `device_id` present, a 16-character `local_key`, and a `version` from 3.1 to 3.5 or blank.
3. IF a field value is invalid, THEN THE Settings_Form SHALL show an error message that names the field.
4. IF any field is invalid, THEN THE Settings_Form SHALL disable the Save control.
5. WHEN a validation request is received, THE Settings_Validator SHALL return every field error in one response rather than only the first.

### Requirement 4: Save settings

**User Story:** As an agent operator, I want to save my changes from the page, so that I never have to edit `agent.ini` by hand.

#### Acceptance Criteria

1. WHEN the user submits valid settings, THE Web_UI SHALL write them to the Settings_File.
2. WHEN the Web_UI writes the Settings_File, THE Web_UI SHALL preserve existing comments and unchanged lines.
3. WHEN the Web_UI writes the Settings_File, THE Web_UI SHALL write the file atomically, so that a failed write leaves the previous file intact.
4. WHERE the operating system is POSIX, THE Web_UI SHALL keep the Settings_File permissions at mode 600.
5. IF the submitted settings fail validation, THEN THE Web_UI SHALL reject the request, leave the Settings_File unchanged and return the per-field errors.
6. IF writing the Settings_File fails, THEN THE Web_UI SHALL show the failure reason and leave the running Agent unchanged.
7. WHEN the saved Settings_File is loaded by `load_settings`, THE Agent SHALL produce the same settings the user submitted.

### Requirement 5: Apply saved settings

**User Story:** As an agent operator, I want my changes to take effect right away, so that I don't have to stop and restart the program.

#### Acceptance Criteria

1. WHEN settings are saved, THE Agent SHALL perform a Reload.
2. WHEN a Reload starts, THE Agent SHALL switch the plug off and stop the queue before the new plug driver starts.
3. WHEN a Reload completes, THE Web_UI SHALL show that the new settings are active.
4. WHEN a Reload completes and the Token_Store holds a token, THE Agent SHALL reconnect to the Hub using that token without requiring re-pairing.
5. IF the Reload fails to start with the new settings, THEN THE Agent SHALL restore the previous running configuration and THE Web_UI SHALL show the error.
6. WHEN the saved `UI.port` differs from the running port, THE Web_UI SHALL tell the user the new port applies after the Agent is restarted.
7. WHILE a Reload is in progress, THE Web_UI SHALL show a "restarting" state and disable the Save control.
8. WHEN `HUB.url` changes and is saved, THE Agent SHALL keep the Token_Store unchanged. 

### Requirement 6: Protect secrets

**User Story:** As an agent operator, I want my credentials kept out of the page, so that they are not exposed by screenshots or shared screens.

#### Acceptance Criteria

1. THE Web_UI SHALL NOT include the value of any Secret_Field in any HTML or JSON response.
2. WHILE a Secret_Field has a stored value, THE Settings_Form SHALL show a "set" indicator in place of the value.
3. WHEN the user submits a Secret_Field left unchanged, THE Web_UI SHALL keep the stored value.
4. WHEN the user enters a new value in a Secret_Field, THE Web_UI SHALL replace the stored value with it.
5. WHEN the user chooses to clear a Secret_Field, THE Web_UI SHALL store an empty value.
6. THE Web_UI SHALL NOT write any Secret_Field value to the activity log or to process logs.
7. THE Web_UI SHALL NOT include the device token from the Token_Store in any response.

### Requirement 7: Restrict access to the local machine

**User Story:** As an agent operator, I want only my own computer to change settings, so that other websites and devices can't reconfigure my pump.

#### Acceptance Criteria

1. THE Web_UI SHALL listen only on 127.0.0.1.
2. IF a request carries a `Host` header other than `127.0.0.1` or `localhost` with the running port, THEN THE Web_UI SHALL reject the request with status 403.
3. IF a state-changing request carries an `Origin` header that differs from the page origin, THEN THE Web_UI SHALL reject the request with status 403.
4. THE Web_UI SHALL accept state-changing requests only with the `POST` or `PUT` method and a JSON content type.
5. IF a state-changing request is rejected, THEN THE Web_UI SHALL leave the Settings_File, the Token_Store and the running Agent unchanged.

### Requirement 8: Guided pairing

**User Story:** As a new user, I want the page to walk me through pairing, so that I don't have to find a code in terminal output.

#### Acceptance Criteria

1. WHILE the Agent is connected to the Hub and unpaired, THE Pairing_Panel SHALL show the Pairing_Code in large type.
2. WHILE the Agent is connected to the Hub and unpaired, THE Pairing_Panel SHALL show the exact `/pair CODE` command for the current Pairing_Code.
3. WHEN the user activates the copy control, THE Pairing_Panel SHALL copy the `/pair CODE` command to the clipboard and confirm the copy.
4. WHILE a Pairing_Code is shown, THE Pairing_Panel SHALL show the time remaining until it expires.
5. WHEN a Pairing_Code expires, THE Pairing_Panel SHALL tell the user the code expired and offer a control to get a new code.
6. WHEN the user activates the new-code control, THE Agent SHALL reconnect to the Hub and THE Pairing_Panel SHALL show the new Pairing_Code.
7. WHILE the Agent is unpaired, THE Pairing_Panel SHALL show numbered steps for pairing from Telegram and for pairing from Discord.
8. WHEN the Agent receives the Paired message from the Hub, THE Pairing_Panel SHALL change to a paired state that shows the owner within 3 seconds, without a page reload.
9. IF the Hub rejects the Agent's pairing, THEN THE Pairing_Panel SHALL show the Hub's reason.
10. WHILE the Agent is disconnected from the Hub, THE Pairing_Panel SHALL show that the Agent is waiting for the Hub, together with the last connection error.

### Requirement 9: Manage an existing pairing

**User Story:** As an agent operator, I want to see and reset my pairing from the page, so that I can move the pump to a different account.

#### Acceptance Criteria

1. WHILE the Agent is paired, THE Pairing_Panel SHALL show the owner and the Agent name.
2. WHEN the user confirms the forget-pairing control, THE Agent SHALL delete the Token_Store and reconnect to the Hub to obtain a new Pairing_Code.
3. WHEN the user activates the forget-pairing control, THE Pairing_Panel SHALL ask for confirmation before deleting anything.
4. IF the user does not confirm, THEN THE Agent SHALL leave the Token_Store unchanged.
5. WHEN the Token_Store is deleted, THE Pairing_Panel SHALL tell the user that the pump must also be removed with `/unpair` in the bot to clear it from the Hub.

### Requirement 10: First-run setup

**User Story:** As a new user, I want to get started from the browser, so that I don't have to create or edit a file first.

#### Acceptance Criteria

1. IF the Settings_File does not exist when the Agent starts, THEN THE Agent SHALL create it from the defaults, start the Web_UI and continue running rather than exiting.
2. WHILE the Settings_File was just created from defaults, THE Web_UI SHALL open on the Settings section with a welcome message.
3. WHEN the user saves settings for the first time, THE Web_UI SHALL move the user to the Pairing section.
4. IF `UI.port` in the Settings_File is 0, THEN THE Agent SHALL NOT start the Web_UI.
5. IF the Settings_File contains invalid values when the Agent starts, THEN THE Agent SHALL start the Web_UI on the default UI port with the Settings section open and the errors shown, and SHALL NOT connect to the Hub or start the plug.
6. THE Agent SHALL print the Web_UI address to the terminal when it starts.

### Requirement 11: Backward compatibility and documentation

**User Story:** As an existing user, I want my setup to keep working, so that upgrading doesn't break my pump.

#### Acceptance Criteria

1. THE Agent SHALL read the same `agent.ini` keys as before, with no renamed or removed keys.
2. THE Agent SHALL continue to print the pairing code in the terminal.
3. THE Agent SHALL use the existing Hub protocol without new message types.
4. WHEN this feature ships, THE project SHALL update `AGENT_SETUP.md`, `AGENT_SETUP_WINDOWS.md` and `CHANGELOG.md` to describe the settings form and guided pairing, in Professor Rusty's voice.

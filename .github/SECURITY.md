# Security

Use the latest numbered release. Preview builds are retained for historical reference.

For a suspected vulnerability, use **Security → Report a vulnerability** if GitHub offers that option. Otherwise open a minimal issue requesting a private contact channel. Omit exploit details, personal data, passwords, recordings and private configuration files from public reports.

MouseChord runs as the current user. Use a standard Windows account and inspect all actions before importing a profile. A profile can start programs, open files and send keystrokes. The focused recorder can include sensitive input, and saved bindings are plain text.

To stop input processing, press **Ctrl + Alt + F8**, then choose **Quit** in the tray. To reset the app, rename `%LOCALAPPDATA%\MouseChord\bindings.json` while it is closed.

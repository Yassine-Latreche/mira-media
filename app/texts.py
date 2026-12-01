"""All user-facing strings in one place. Neutral naming throughout."""

WELCOME = (
    "👋 Hi {name}! I'm Mira.\n\n"
    "Send me a link and I'll fetch it for you — "
    "audio 🎵 or video 🎬, your choice.\n\n"
    "Use /help to see everything I can do."
)

NEED_PASSWORD = (
    "🔒 This is a private bot.\n\n"
    "Please send the access password to activate it."
)

WRONG_PASSWORD = "❌ Wrong password. Try again."

LOCKED_OUT = (
    "⏳ Too many wrong attempts. "
    "Please wait 15 minutes and try again."
)

NOT_INVITED = "🚫 Sorry, this bot is not open to everyone."

SEND_LINK = "🔗 Send me a link and I'll take care of the rest."

INVALID_LINK = (
    "⚠️ That link doesn't look supported. "
    "Please send a direct video or audio page link."
)

FETCHING = "🔍 Fetching info…"

PROBE_FAILED = (
    "😕 I couldn't read that link. It may be private, "
    "age-restricted, removed, or temporarily blocking automated access."
)

PLAYLIST_NOT_SUPPORTED = (
    "📃 Playlists aren't supported — please send a single video link."
)

CHOOSE_FORMAT = "“{title}”\n{duration}Pick audio or video:"

CHOOSE_RESOLUTION = "🎬 Pick a resolution:"

CHOOSE_TRACK = "🎧 This has more than one soundtrack. Pick one:"

DOWNLOADING = "⏳ Downloading… this can take a minute."

PROCESSING = "⚙️ Processing (merging audio/video)…"

UPLOADING = "📤 Uploading to Telegram…"

PROGRESS = "⏳ Downloading… {percent} ({done} / {total})"

TOO_LARGE = (
    "📦 That file is {size}, over the {limit} MB limit.\n"
    "Pick a lower resolution or Audio (small) instead — "
    "your request is still open below. 👇"
)

UPLOAD_FAILED = "😕 The download worked but I couldn't send the file. Try again."

DOWNLOAD_FAILED = (
    "😕 The download failed. The source may block automated access — "
    "try again later."
)

NO_FILE = "😕 The download finished but produced no file."

CANCELLED = "🚫 Cancelled. Send a new link whenever you're ready."

EXPIRED = "⌛ This request expired. Send the link again."

NOT_YOURS = "🙅 This isn't yours to manage."

DELETED_OK = "✅ Deleted from the server. Your copy in this chat is untouched."

ALREADY_GONE = "🤷 Already gone from the server."

UNKNOWN_COMMAND = "🤔 I didn't understand that. Send a link, or try /help."

HELP = (
    "📖 *How to use Mira*\n\n"
    "1️⃣ Send a video or audio page link\n"
    "2️⃣ Choose *audio* 🎵 or *video* 🎬\n"
    "3️⃣ Pick a soundtrack or resolution if asked\n"
    "4️⃣ After delivery, tap *Delete from server* 🗑 to free disk space\n\n"
    "Commands:\n"
    "/cancel — drop the current request\n"
    "/help — this message"
)

ADMIN_HELP = (
    "\n\n*Admin:*\n"
    "/users — list authorized users\n"
    "/revoke `<id>` — remove a user's access\n"
    "/disk — storage usage\n"
    "/cleanup — run retention cleanup now"
)

REVOKED = "✅ User `{user_id}` no longer has access."
REVOKE_USAGE = "Usage: /revoke `<user_id>`"
USER_NOT_FOUND = "🤷 No authorized user with id `{user_id}`."


def format_duration(seconds: float | int | None) -> str:
    if not seconds:
        return ""
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"⏱ {hours}:{minutes:02d}:{secs:02d}\n"
    return f"⏱ {minutes}:{secs:02d}\n"

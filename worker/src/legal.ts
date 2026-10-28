// vibetracks.dev/privacy and /terms: what Google's OAuth review asks for before the sign-in can be published to
// production. One Google client and one sign-in serve Vibe Tracks, Robot Parts and folder-sync (folder-sync PEP 0003:
// one account across the apps, folder-sync-accounts), so both pages cover that shared account, operated by BAM Robotics
// (the coordinator, Oct 27). Static pages in the sign-in card's own style (tokens.css, site/account.css), served with
// the account pages' headers (the strict policy, never framed), and linked from the page's own cards.
//
// WHY each claim is one the code holds: sign-in asks Google for the default scopes only (name, email, picture); a
// session row keeps its user agent and IP (Better Auth's session table); each person's files live under users/<id>/
// and only that account's short-lived keys open it (PEP 0002/0003); a usage figure is kept for the quota (PEP 0003
// §3.7); Vibe Tracks' adapters emit metadata only and its online copy is checked before it leaves a machine
// (vibetracks/core/online.py); a replaced or deleted file is kept 30 days in _trash/ and then expires.

export const UPDATED = "October 27, 2026";
export const OPERATOR = "BAM Robotics";
/** The operator's contact, for questions and deletion requests. */
export const CONTACT = "zach.yamaoka@gmail.com";

const mail = `<a href="mailto:${CONTACT}">${CONTACT}</a>`;

export const PRIVACY = `<h1>Privacy</h1>
<p class="vt-acct-small">${OPERATOR} · updated ${UPDATED}</p>
<p>One account signs you in to Vibe Tracks (vibetracks.dev), Robot Parts (robotparts.dev) and folder-sync, the tool
that keeps their folders in sync between your computers. ${OPERATOR} runs all three. This page says what that account
stores, why, and how to have it deleted.</p>
<h2>What is stored</h2>
<ul>
<li><b>Your account.</b> When you sign in with Google: your name, email address and profile picture, and the sign-in
tokens Google returns, which are used only to sign you in. Nothing else is asked of Google. If you sign in with a code
sent by email instead, your address is passed to the email service that delivers the code.</li>
<li><b>Your sign-ins.</b> One session for each browser or computer you sign in on, with the name it gives (its user
agent) and the IP address it signed in from, so you can see where you are signed in and so sign-in can be
rate-limited.</li>
<li><b>Your synced files.</b> The folders your own computers sync, and the files you save on the apps' pages, stored in
Cloudflare R2 under a folder of their own that only your account's short-lived keys can open. For Vibe Tracks these are
your tracks' notes, what your projects measured, when your coding agents' sessions ran (metadata such as times,
branch and model) and the view your main computer computes for its page. With folder-sync, the files you put in a
folder you sync.</li>
<li><b>How much you store,</b> in bytes and files, to keep each account within its storage limit.</li>
</ul>
<h2>What is never stored</h2>
<ul>
<li>Your coding agents' prompts, replies, transcripts or tool output. Vibe Tracks records only metadata about sessions,
and checks every copy it puts online.</li>
<li>Passwords (Google or an emailed code signs you in) and payment details (there are none).</li>
</ul>
<h2>How it is used</h2>
<ul>
<li>Only to sign you in, to show you your own files on the apps' pages and to keep your computers in sync. There are no
ads and no analytics of what you store.</li>
<li>Your files are yours alone. Others see a folder only if you make it public or name them as its readers, and a Vibe
Tracks share shows only what it lists, to the people it names.</li>
<li>Nothing is sold, and nothing is shared with anyone else. Cloudflare hosts the sites, the account database and the
storage, and processes requests to run them; Google provides sign-in.</li>
</ul>
<h2>Cookies</h2>
<p>One cookie on each app's site keeps you signed in. There are no tracking or advertising cookies.</p>
<h2>Keeping and deleting</h2>
<ul>
<li>Your account and files are kept while you use them. You can sign out of any browser or computer at any time.</li>
<li>To delete your account and every file stored under it, email ${mail} from the address you sign in with. A file a
computer replaced or deleted is kept for 30 days so a mistake can be undone, and then expires on its own.</li>
</ul>
<h2>Changes and questions</h2>
<p>If this page changes, the date at the top changes with it. Questions: ${mail}.</p>`;

export const TERMS = `<h1>Terms</h1>
<p class="vt-acct-small">${OPERATOR} · updated ${UPDATED}</p>
<p>These terms cover the one account that signs you in to Vibe Tracks (vibetracks.dev), Robot Parts (robotparts.dev)
and folder-sync, and your use of them. ${OPERATOR} runs them as a personal project, free to use. By using them you agree
to these terms.</p>
<h2>As is</h2>
<p>They are provided as is, without warranty of any kind. They may have bugs, lose data or be unavailable. Your
computers keep your files; the apps keep copies, so keep your own.</p>
<h2>They may change</h2>
<p>The apps, their storage limits and these terms may change, or stop, at any time. The date at the top says when these
terms last changed.</p>
<h2>Your account</h2>
<ul>
<li>One person per account. Keep your Google account secure: whoever holds it can read your files.</li>
<li>Each account has a storage limit; past it, new uploads wait until you delete files.</li>
<li>You are responsible for what you sync and save. Do not store anything you have no right to, or anything unlawful.
An account used for abuse may be removed.</li>
</ul>
<h2>Liability</h2>
<p>To the extent the law allows, ${OPERATOR} is not liable for any loss that comes from using these apps.</p>
<h2>Privacy and contact</h2>
<p>What is stored and how to delete it: <a href="/privacy">Privacy</a>. Contact: ${mail}.</p>`;

/** The links every account page carries (the page's own cards, these two pages). */
export const LINKS = '<a href="/privacy" data-testid="vt-link-privacy">Privacy</a> · <a href="/terms" data-testid="vt-link-terms">Terms</a>';

# RomMStore+: linking your store accounts

RomMStore+ imports the PC games you own on Steam, GOG, Epic, Xbox, Battle.net, EA and Ubisoft Connect, and keeps them in sync by itself. You link each store once, in **Profile → Store accounts**. After that RomMStore+ syncs every store on a schedule and renews the saved sign-in on each sync.

None of these stores offers a sign-in for other apps, so a few of them ask you to copy one value from your browser. This page walks through each one, including the parts that tripped us up.

## Before you start

| Need                                                 | Why                                                                 |
| ---------------------------------------------------- | ------------------------------------------------------------------- |
| A desktop browser (Chrome, Edge, Firefox)            | EA, Ubisoft and Battle.net need the browser's developer tools (F12) |
| To be signed in to the store **in the same browser** | The value you copy comes from that sign-in                          |
| RomMStore+ open in another tab                       | You paste the value straight into it                                |

The values you paste are sign-in keys. RomMStore+ encrypts them in its database and never shows them again. Never paste them anywhere else, and never send them in a chat or an email.

## At a glance

| Store      | What you do                             | What you paste                                  | Renewed by itself |
| ---------- | --------------------------------------- | ----------------------------------------------- | ----------------- |
| Steam      | Type your profile                       | Nothing                                         | Yes               |
| GOG        | Sign in on the tab RomMStore+ opens     | The address of the blank page GOG ends on       | Yes               |
| Epic       | Sign in on the tab RomMStore+ opens     | The whole text page with `authorizationCode`    | Yes               |
| Xbox       | Sign in on the tab RomMStore+ opens     | The address of the blank page Microsoft ends on | Yes               |
| Battle.net | Sign in, then F12                       | The `BA-tassadar` cookie                        | Yes               |
| EA         | Sign in, open the cookie page, then F12 | The `remid` cookie                              | Yes               |
| Ubisoft    | Sign in, then F12                       | The `PRODrememberMe` local storage value        | Yes               |

## Steam

1. In **Store accounts → Steam**, sign in or type your Steam profile.
2. On Steam, set **Profile → Edit profile → Privacy settings → Game details** to **Public**. With private game details Steam returns an empty library.

## GOG, Epic and Xbox

These three use the store's own sign-in page.

1. Click **Link** for the store. A new tab opens on the store's sign-in page.
2. Sign in there.
3. The store then ends on a page that looks broken. That is expected:
   - **GOG** and **Xbox**: a blank page. Copy that page's **address** from the address bar.
   - **Epic**: a page of plain text with `authorizationCode`. Copy **all** of the text.
4. Paste it in RomMStore+ and click **Link**.

The code in that page only lasts a few minutes, so paste it right away.

## Battle.net

1. Click **Open Battle.net** and sign in.
2. Press **F12**, open **Application → Cookies → https://account.battle.net**.
3. Copy the value of **BA-tassadar** and paste it in RomMStore+.

If you'd rather not keep a sign-in, open the game list instead, copy the whole page and paste it. That imports the games once, without syncing later.

## EA

1. Click **Open EA** and sign in on ea.com.
2. Click **Open the cookie page**. It shows a short line of text, which you can ignore.
   Opening `accounts.ea.com` by hand doesn't work: that address shows nothing, and the cookie only appears after you visit this page.
3. Press **F12**, open **Application → Cookies → https://accounts.ea.com**.
4. Copy the value of **remid** and paste it in RomMStore+.

## Ubisoft Connect

1. Click **Open Ubisoft Connect** (`www.ubisoft.com/…/ubisoft-connect`) and sign in, ticking **Keep me signed in**.
   The sign-in opens in a new window on `connect.ubisoft.com`. When it closes, go back to the `ubisoft.com` tab.
2. Press **F12**, open **Application → Local storage → https://www.ubisoft.com**. This one is in **Local storage**, not in Cookies.
3. Copy the **whole value** of **PRODrememberMe** and paste it in RomMStore+ **right away**.

Each Ubisoft value works only once. If RomMStore+ answers `Nonce was not found`, sign out and back in on ubisoft.com to get a fresh value, then paste it again.

## When a sign-in expires

A store can still end a saved sign-in, for example after you change your password. RomMStore+ then warns you in **Store accounts**. Link that store again with the steps above. Your games, playtime and collections stay where they are.

## One instance per account

A store account belongs in **one** RomMStore+ instance. EA and Ubisoft hand out a new sign-in on every sync, which ends the one before it. If two instances sync the same account, each one keeps signing the other out.

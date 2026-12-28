# Quick start: your first Laravel site

From an empty panel to a Laravel site open in your browser. Every step is done in the panel, except DNS and certificates (step 3), which need Terminal on the Mac once.

While something is still open, the **Start here** card on the **Overview**, below the state of the server, lists the same steps, and its buttons take you to the right place. Steps that are done no longer show, so just work from the top.

## 1. Install PHP and Composer
1. Open **Runtimes**.
2. On the **PHP** card, press **Install** next to the newest version. It installs in the background; progress shows in the bottom-right corner and under **Jobs**.
3. On the **Composer** card, press **Install Composer**.

## 2. Install a database engine
1. Open **Databases**. While there is no engine yet, the page shows the **Install a database engine** card.
2. Press **Install** next to MariaDB. Choose MySQL if the server you deploy to uses MySQL. Laravel from **Quick install** uses one of these two.
3. The dialog names the download size, the disk space and the port it will use. Press **Install MariaDB**, and enter your panel password if asked.

As soon as it finishes, the engine shows on that page. The root password is random and stays on this Mac; you do not have to write it down.

If the dialog says that a port is in use, another database is already running, for example from DBngin, XAMPP or Docker. Quit the program it names, then press **Check again**.

## 3. DNS and certificates (once)
This makes `.lab` addresses open on this Mac without a certificate warning.
1. Open **Settings**, then press **Check** on the **Installation health** card.
2. On the lines **DNS for .lab on this Mac** and **Local certificates on this Mac**, press **Copy**, then run the command in Terminal on the Mac. It asks for your Mac password.
3. Press **Check again**. Both lines move to the **Done** section.

If both lines are already under **Done**, skip this step.

## 4. Create the site
1. Open **Websites**, then press **Quick install**.
2. Choose **Laravel**, fill in the **Site name** (for example `my-shop`), then press **Install** and enter your panel password if asked.
3. Wait a few minutes. The panel creates the project folder, a database, the `.env` file, the first tables, and the site. If it fails midway, everything it just created is removed, so you can use the same name again.
4. If you leave the dialog open, the page of the site opens by itself when it finishes. If you closed it, press **Manage** next to the site under **Websites**.
5. Press **Open site**: the Laravel start page shows at `https://my-shop.lab`.

The project files are in `~/MacPanel/wwwroot/my-shop`. Open that folder in your editor and start working.

Already have a project? Use **Add site**. The Websites chapter explains how.

## 5. After the site runs
- **Queues and scheduled tasks.** Open **Workers and cron**. The **Laravel projects** card checks your code and offers **Create scheduler** or **Create worker** when they are needed.
- **Database.** On the **Databases** page, the **Access** button shows the user name and password of the project database.
- **Backups.** A daily backup is already scheduled, but it is still on the same disk as the data. Choose another disk on the **Backups** page.
- **Phones and other laptops.** Connect Tailscale under **System**, tab **Tailscale**, then trust the certificate on that device as described in the Websites chapter.

## If something fails
- **The database install stopped midway.** The message names the last step and the reason, for example the internet connection. Press **Install** again: finished steps are skipped, and existing data is not overwritten.
- **Another package job is running.** The panel does one Homebrew installation at a time. Wait until it finishes under **Jobs**, then press **Check again**.
- **The site does not open.** See **Installation health** in **Settings**. It names the part that failed, the reason, and the command that fixes it.

You can close the **Start here** card at any time, and it is then closed for every account and device. It also stays away once everything has been done. While something is still open, you can show it again from **Installation health**.

# J & D Institute of Nursing — Lab Inventory & Issuing Register

Cloud-ready Flask portal with dual database support (**Neon PostgreSQL** online + **SQLite** local offline fallback), role-based Tutor/Admin access, auto-generated barcode labels, customizable reports, and May/November bi-annual audit tracking.

---

## Option 1: Make It Live Online Anywhere (GitHub + Vercel + Neon PostgreSQL)

### Step 1: Create Free PostgreSQL Database on Neon
1. Go to [https://neon.tech](https://neon.tech) and sign in.
2. Click **Create Project** and name it `nursing-lab-inventory`.
3. Copy your `DATABASE_URL` connection string:
   ```
   postgresql://neondb_owner:password@ep-xxxxx.aws.neon.tech/neondb?sslmode=require
   ```

### Step 2: Push to GitHub
1. Create a new repository on [https://github.com/new](https://github.com/new) named `nursing-lab-inventory`.
2. Link it once from this folder:
   ```bash
   git remote add origin https://github.com/pintugehlot178-png/nursing-lab-inventory.git
   ```
3. Double-click `PUSH_TO_GITHUB.bat` to commit and push.

### Step 3: Deploy on Vercel
1. Go to [https://vercel.com](https://vercel.com) ➔ **Add New...** ➔ **Project**.
2. Import your `nursing-lab-inventory` GitHub repository.
3. Add Environment Variables:
   - `DATABASE_URL` = *(your Neon PostgreSQL connection string)*
   - `SECRET_KEY` = *(any long random string, e.g., 32+ characters)*
4. Click **Deploy**. Your portal will be live at `https://nursing-lab-inventory.vercel.app` (tables and default accounts auto-seed on first load).

*(Alternative: Deploy directly to Render/Railway using the included `Procfile` with `DATABASE_URL` and `SECRET_KEY` set.)*

---

## Option 2: Instant Online on College Wi-Fi / LAN
1. Double-click `run.bat`.
2. The console prints your **Network URL** (e.g. `http://192.168.x.x:5000`).
3. Any laptop, PC, or tablet on the same college Wi-Fi/LAN can open that URL directly.

---

## Default Login Credentials
- **Admin (All Labs)**: `admin` / `admin123`
- **Foundation Tutor**: `neha` / `tutor123`
- **OBG/Pedia Tutor**: `meera` / `tutor123`
- **Community Tutor**: `kavita` / `tutor123`
- **Central Store Tutor**: `rakesh` / `tutor123`

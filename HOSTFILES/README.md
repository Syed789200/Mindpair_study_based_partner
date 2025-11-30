# Mindpair Hosting Guide

This directory contains all the necessary files to host your Mindpair Flask application on various platforms.

## 📁 Files Included

- `requirements.txt` - Python dependencies
- `wsgi.py` - WSGI entry point for production
- `Procfile` - Heroku deployment configuration
- `nginx.conf` - Nginx reverse proxy configuration
- `systemd.service` - Linux service configuration
- `Dockerfile` - Docker container configuration
- `docker-compose.yml` - Docker Compose setup
- `gunicorn.conf.py` - Gunicorn WSGI server configuration
- `.env.example` - Environment variables template

## 🚀 Deployment Options

### 1. **Local Development**
```bash
cd Mindpair
python app.py
```

### 2. **Local Network Access**
```bash
cd Mindpair
python app.py  # App runs on 0.0.0.0:5000
```

### 3. **Heroku Deployment**
```bash
# Install Heroku CLI
# Create Heroku app
heroku create your-app-name
heroku config:set SECRET_KEY=your-secret-key

# Deploy
git push heroku main
```

### 4. **Docker Deployment**
```bash
# Build and run with Docker Compose
docker-compose up -d

# Or build manually
docker build -t mindpair .
docker run -p 8000:8000 mindpair
```

### 5. **VPS/Cloud Server (Ubuntu/Debian)**
```bash
# Install dependencies
sudo apt update
sudo apt install python3-pip nginx

# Setup virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure systemd
sudo cp systemd.service /etc/systemd/system/mindpair.service
sudo systemctl enable mindpair
sudo systemctl start mindpair

# Configure nginx
sudo cp nginx.conf /etc/nginx/sites-available/mindpair
sudo ln -s /etc/nginx/sites-available/mindpair /etc/nginx/sites-enabled/
sudo systemctl restart nginx
```

## 🔧 Configuration

1. **Copy environment file:**
   ```bash
   cp .env.example .env
   ```

2. **Edit `.env` with your settings:**
   ```
   SECRET_KEY=your-actual-secret-key
   FLASK_ENV=production
   ```

3. **Update paths in configuration files:**
   - Replace `/path/to/your/mindpair` with actual path
   - Replace `your-domain.com` with your domain
   - Update database paths as needed

## 🌐 Access Your App

- **Local:** `http://localhost:5000`
- **Network:** `http://your-ip:5000`
- **Production:** `https://your-domain.com`

## 📝 Notes

- Make sure to update all placeholder paths in configuration files
- Set proper file permissions for production
- Configure SSL/TLS for production deployments
- Backup your `mindpair.db` database regularly

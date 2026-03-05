from flask import Flask, render_template_string, request, jsonify, redirect, make_response
from sqlalchemy import create_engine, Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from datetime import datetime
import secrets
import os
from werkzeug.security import generate_password_hash, check_password_hash
from flask_cors import CORS

# Настройка БД
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    engine = create_engine(DATABASE_URL, echo=False, pool_pre_ping=True)
else:
    engine = create_engine('sqlite:///messenger.db', echo=False, connect_args={'check_same_thread': False})

SECRET_KEY = os.environ.get('SECRET_KEY', secrets.token_hex(32))
app = Flask(__name__)
app.secret_key = SECRET_KEY
CORS(app, supports_credentials=True)
Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(256), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    avatar_color = Column(String(20), default='6366f1')

class Message(Base):
    __tablename__ = 'messages'
    id = Column(Integer, primary_key=True)
    sender_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    recipient_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    content = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.now)

def init_db():
    Base.metadata.create_all(engine)

def get_db():
    return sessionmaker(bind=engine)()

def get_current_user():
    username = request.cookies.get('username')
    if not username:
        return None
    db = get_db()
    user = db.query(User).filter_by(username=username).first()
    db.close()
    return user

def generate_avatar_color():
    import random
    colors = ['6366f1', '10b981', 'f59e0b', 'ef4444', '8b5cf6', 'ec4899', '0891b2', '7c3aed']
    return random.choice(colors)

@app.route('/')
def index():
    user = get_current_user()
    if user:
        return redirect('/chat')
    return render_template_string(HTML_TEMPLATE)

@app.route('/chat')
def chat():
    user = get_current_user()
    if not user:
        return redirect('/')
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/me')
def api_me():
    user = get_current_user()
    if user:
        return jsonify({'id': user.id, 'username': user.username, 'avatar_color': user.avatar_color or '6366f1'})
    return jsonify(None)

@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.json
    username = data.get('username', '').strip()
    password = data.get('password', '')
    if not username or len(username) < 2:
        return jsonify({'success': False, 'message': 'Username too short'})
    if not password or len(password) < 6:
        return jsonify({'success': False, 'message': 'Password too short'})
    db = get_db()
    try:
        if db.query(User).filter_by(username=username).first():
            return jsonify({'success': False, 'message': 'User exists'})
        user = User(username=username, password_hash=generate_password_hash(password), avatar_color=generate_avatar_color())
        db.add(user)
        db.commit()
        resp = make_response(jsonify({'success': True, 'user': {'id': user.id, 'username': user.username, 'avatar_color': user.avatar_color}}))
        resp.set_cookie('username', username, max_age=60*60*24*30, samesite='lax')
        return resp
    except Exception as e:
        db.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        db.close()

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.json
    username = data.get('username', '').strip()
    password = data.get('password', '')
    if not username or len(username) < 2:
        return jsonify({'success': False, 'message': 'Invalid username'})
    db = get_db()
    try:
        user = db.query(User).filter_by(username=username).first()
        if not user or not user.password_hash or not check_password_hash(user.password_hash, password):
            return jsonify({'success': False, 'message': 'Invalid credentials'})
        resp = make_response(jsonify({'success': True, 'user': {'id': user.id, 'username': user.username, 'avatar_color': user.avatar_color}}))
        resp.set_cookie('username', username, max_age=60*60*24*30, samesite='lax')
        return resp
    finally:
        db.close()

@app.route('/api/users')
def api_users():
    user = get_current_user()
    if not user:
        return jsonify([])
    db = get_db()
    try:
        users = db.query(User).filter(User.id != user.id).all()
        return jsonify([{'id': u.id, 'username': u.username, 'avatar_color': u.avatar_color or '6366f1'} for u in users])
    finally:
        db.close()

@app.route('/api/messages')
@app.route('/api/messages/<int:recipient_id>')
def api_messages(recipient_id=None):
    user = get_current_user()
    if not user:
        return jsonify([])
    db = get_db()
    try:
        if recipient_id:
            msgs = db.query(Message).filter(
                ((Message.sender_id == user.id) & (Message.recipient_id == recipient_id)) |
                ((Message.sender_id == recipient_id) & (Message.recipient_id == user.id))
            ).order_by(Message.created_at.asc()).all()
        else:
            msgs = db.query(Message).filter(Message.recipient_id.is_(None)).order_by(Message.created_at.asc()).all()
        result = []
        for m in msgs:
            sender = db.query(User).filter_by(id=m.sender_id).first()
            result.append({'id': m.id, 'sender': sender.username if sender else 'Unknown', 'content': m.content, 'created_at': m.created_at.strftime('%H:%M'), 'is_mine': m.sender_id == user.id})
        return jsonify(result)
    finally:
        db.close()

@app.route('/api/send', methods=['POST'])
def api_send():
    user = get_current_user()
    if not user:
        return jsonify({'success': False, 'message': 'Not authorized'})
    data = request.json
    content = data.get('content', '').strip()
    recipient_id = data.get('recipient_id')
    if not content:
        return jsonify({'success': False, 'message': 'Empty message'})
    db = get_db()
    try:
        db.add(Message(sender_id=user.id, recipient_id=recipient_id if recipient_id else None, content=content))
        db.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        db.close()

@app.route('/api/logout')
def api_logout():
    resp = make_response(jsonify({'success': True}))
    resp.delete_cookie('username')
    return resp

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000)

HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Messenger</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
:root{--bg:#0f172a;--surface:#1e293b;--primary:#6366f1;--text:#fff;--text-secondary:#94a3b8;--border:#334155;--message-me:#4f46e5;--message-other:#3f3f5f;--success:#10b981;--error:#ef4444}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:linear-gradient(135deg,#0f172a,#1e1b4b);min-height:100vh;overflow:hidden}
.container{max-width:1400px;margin:0 auto;height:100vh;display:flex;flex-direction:column}
.login-page{flex:1;display:flex;align-items:center;justify-content:center}
.login-card{background:var(--surface);border-radius:24px;padding:50px 40px;width:100%;max-width:420px;box-shadow:0 25px 50px -12px rgba(0,0,0,0.5);text-align:center}
.login-icon{font-size:80px;margin-bottom:20px}
.login-title{font-size:32px;font-weight:700;margin-bottom:8px}
.login-subtitle{color:var(--text-secondary);margin-bottom:30px}
.input-group{margin-bottom:20px;text-align:left}
.input-group label{display:block;margin-bottom:8px;font-weight:600;font-size:14px}
.input-group input{width:100%;padding:16px;border:2px solid var(--border);border-radius:12px;font-size:16px;background:var(--bg);color:var(--text)}
.input-group input:focus{outline:none;border-color:var(--primary)}
.btn{width:100%;padding:16px;background:linear-gradient(135deg,var(--primary),#4f46e5);color:#fff;border:none;border-radius:12px;font-size:16px;font-weight:600;cursor:pointer}
.btn:hover{transform:translateY(-2px)}
.btn-secondary{background:transparent;border:2px solid var(--border);margin-top:12px}
.btn-secondary:hover{border-color:var(--primary)}
.error-msg{color:var(--error);margin-top:15px;font-size:13px}
.toggle-link{color:var(--primary);cursor:pointer;text-decoration:underline;margin-top:15px;display:block;font-size:14px}
.form-section{display:none}
.form-section.active{display:block}
.chat-page{flex:1;display:flex;flex-direction:column;overflow:hidden}
.header{background:var(--surface);padding:16px 24px;display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--border)}
.header-left{display:flex;align-items:center;gap:12px}
.avatar{width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#6366f1,#8b5cf6);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:18px}
.user-info h2{font-size:16px;font-weight:600}
.user-info span{font-size:13px;color:var(--success)}
.logout-btn{padding:10px 20px;background:var(--bg);border:1px solid var(--border);border-radius:8px;color:var(--text);cursor:pointer;font-size:14px}
.chat-body{flex:1;display:flex;overflow:hidden}
.users-panel{width:300px;background:var(--surface);border-right:1px solid var(--border);display:flex;flex-direction:column}
.users-header{padding:16px 20px;border-bottom:1px solid var(--border);font-weight:600}
.users-list{flex:1;overflow-y:auto;padding:10px}
.user-item{padding:12px 16px;border-radius:8px;cursor:pointer;display:flex;align-items:center;gap:12px;margin-bottom:4px}
.user-item:hover{background:var(--bg)}
.user-item.active{background:rgba(99,102,241,0.3)}
.user-avatar{width:44px;height:44px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:18px;color:#fff}
.user-info-list{flex:1}
.user-name{font-weight:600;font-size:14px}
.user-status{font-size:12px;color:var(--success);margin-top:2px}
.chat-panel{flex:1;display:flex;flex-direction:column;background:var(--bg)}
.chat-title{padding:16px 20px;background:var(--surface);border-bottom:1px solid var(--border);font-weight:600}
.messages{flex:1;overflow-y:auto;padding:20px;display:flex;flex-direction:column;gap:12px}
.message{display:flex;flex-direction:column;max-width:60%}
.message.me{align-self:flex-end;align-items:flex-end}
.message.other{align-self:flex-start;align-items:flex-start}
.message-bubble{padding:12px 18px;border-radius:18px;font-size:15px}
.message.me .message-bubble{background:var(--message-me);border-bottom-right-radius:4px}
.message.other .message-bubble{background:var(--message-other);border-bottom-left-radius:4px}
.message-time{font-size:11px;color:var(--text-secondary);margin-top:4px}
.chat-input-area{padding:16px 20px;background:var(--surface);border-top:1px solid var(--border);display:flex;gap:12px}
.chat-input{flex:1;padding:14px 20px;border:2px solid var(--border);border-radius:24px;font-size:15px;background:var(--bg);color:var(--text)}
.chat-input:focus{outline:none;border-color:var(--primary)}
.send-btn{width:50px;height:50px;border-radius:50%;background:var(--primary);color:#fff;border:none;cursor:pointer;font-size:20px;display:flex;align-items:center;justify-content:center}
.send-btn:disabled{background:var(--border);cursor:not-allowed}
.empty-state{text-align:center;padding:80px 20px;color:var(--text-secondary);margin:auto}
.empty-state .icon{font-size:64px;margin-bottom:16px;opacity:0.5}
</style>
</head>
<body>
<div class="container">
<div id="loginPage" class="login-page">
<div class="login-card">
<div class="login-icon">&#128172;</div>
<h1 class="login-title">Messenger</h1>
<p class="login-subtitle" id="loginSubtitle">Enter your name</p>
<div id="loginForm" class="form-section active">
<div class="input-group"><label>Username</label><input type="text" id="loginUsername" placeholder="Your name" maxlength="20"></div>
<div class="input-group"><label>Password</label><input type="password" id="loginPassword" placeholder="Password" maxlength="50"></div>
<button class="btn" id="loginBtn">Login</button>
<div id="loginError" class="error-msg"></div>
<span class="toggle-link" id="showRegLink">No account? Register</span>
</div>
<div id="registerForm" class="form-section">
<div class="input-group"><label>Username</label><input type="text" id="regUsername" placeholder="Your name" maxlength="20"></div>
<div class="input-group"><label>Password</label><input type="password" id="regPassword" placeholder="Min 6 characters" maxlength="50"></div>
<div class="input-group"><label>Confirm Password</label><input type="password" id="regPasswordConfirm" placeholder="Repeat password" maxlength="50"></div>
<button class="btn" id="regBtn">Register</button>
<div id="registerError" class="error-msg"></div>
<span class="toggle-link" id="showLoginLink">Have account? Login</span>
</div>
</div>
</div>
<div id="chatPage" class="chat-page" style="display:none">
<header class="header">
<div class="header-left">
<div class="avatar" id="userAvatar">A</div>
<div class="user-info"><h2 id="headerUsername">User</h2><span>Online</span></div>
</div>
<button class="logout-btn" id="logoutBtn">Logout</button>
</header>
<div class="chat-body">
<aside class="users-panel">
<div class="users-header">Users (<span id="usersCount">0</span>)</div>
<div class="users-list" id="usersList"></div>
</aside>
<main class="chat-panel">
<div class="chat-title" id="chatTitle">General Chat</div>
<div class="messages" id="messagesContainer"><div class="empty-state"><div class="icon">&#128172;</div><div>Start chatting!</div></div></div>
<div class="chat-input-area">
<input type="text" class="chat-input" id="messageInput" placeholder="Type a message...">
<button class="send-btn" id="sendBtn" disabled>&#10148;</button>
</div>
</main>
</div>
</div>
</div>
<script>
var currentUser=null,users=[],messages=[],selectedUserId=0,refreshInterval=null;
function init(){fetch('/api/me').then(function(r){return r.json()}).then(function(user){if(user){currentUser=user;showChat()}})}
function showLogin(){document.getElementById('loginForm').classList.add('active');document.getElementById('registerForm').classList.remove('active');document.getElementById('loginSubtitle').textContent='Enter login details';document.getElementById('loginError').textContent=''}
function showRegister(){document.getElementById('loginForm').classList.remove('active');document.getElementById('registerForm').classList.add('active');document.getElementById('loginSubtitle').textContent='Create account';document.getElementById('registerError').textContent=''}
function register(){var username=document.getElementById('regUsername').value.trim();var password=document.getElementById('regPassword').value;var passwordConfirm=document.getElementById('regPasswordConfirm').value;var errorEl=document.getElementById('registerError');if(!username){errorEl.textContent='Enter username';return}if(username.length<2){errorEl.textContent='Username too short';return}if(!password){errorEl.textContent='Enter password';return}if(password.length<6){errorEl.textContent='Password too short';return}if(password!==passwordConfirm){errorEl.textContent='Passwords do not match';return}fetch('/api/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:username,password:password})}).then(function(r){return r.json()}).then(function(result){if(result.success){currentUser=result.user;showChat()}else{errorEl.textContent=result.message}})}
function login(){var username=document.getElementById('loginUsername').value.trim();var password=document.getElementById('loginPassword').value;var errorEl=document.getElementById('loginError');if(!username){errorEl.textContent='Enter username';return}if(!password){errorEl.textContent='Enter password';return}fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:username,password:password})}).then(function(r){return r.json()}).then(function(result){if(result.success){currentUser=result.user;showChat()}else{errorEl.textContent=result.message}})}
function logout(){fetch('/api/logout').then(function(){location.reload()})}
function showChat(){document.getElementById('loginPage').style.display='none';document.getElementById('chatPage').style.display='flex';document.getElementById('headerUsername').textContent=currentUser.username;document.getElementById('userAvatar').textContent=currentUser.username.charAt(0).toUpperCase();loadUsers();loadMessages();refreshInterval=setInterval(function(){loadUsers();loadMessages()},3000)}
function loadUsers(){fetch('/api/users').then(function(r){return r.json()}).then(function(data){users=data;document.getElementById('usersCount').textContent=users.length;renderUsers()})}
function renderUsers(){var container=document.getElementById('usersList');var html='<div class="user-item'+(selectedUserId===0?' active':'')+'" onclick="selectUser(0,\'General Chat\')"><div class="user-avatar" style="background:#6366f1">&#128172;</div><div class="user-info-list"><div class="user-name">General Chat</div><div class="user-status">All users</div></div></div>';users.forEach(function(user){html+='<div class="user-item'+(selectedUserId===user.id?' active':'')+'" onclick="selectUser('+user.id+',\''+user.username+'\')"><div class="user-avatar" style="background:#'+user.avatar_color+'">'+user.username.charAt(0).toUpperCase()+'</div><div class="user-info-list"><div class="user-name">'+escapeHtml(user.username)+'</div><div class="user-status">Online</div></div></div>'});container.innerHTML=html}
function selectUser(userId,username){selectedUserId=userId;document.getElementById('chatTitle').textContent=username;renderUsers();loadMessages()}
function loadMessages(){var url=selectedUserId===0?'/api/messages':'/api/messages/'+selectedUserId;fetch(url).then(function(r){return r.json()}).then(function(data){messages=data;renderMessages()})}
function renderMessages(){var container=document.getElementById('messagesContainer');if(messages.length===0){container.innerHTML='<div class="empty-state"><div class="icon">&#128172;</div><div>Start chatting!</div></div>';return}var html='';messages.forEach(function(msg){html+='<div class="message'+(msg.is_mine?' me':' other')+'"><div class="message-bubble">'+escapeHtml(msg.content)+'</div><div class="message-time">'+escapeHtml(msg.sender)+' &bull; '+msg.created_at+'</div></div>'});container.innerHTML=html;container.scrollTop=container.scrollHeight}
function sendMessage(){var input=document.getElementById('messageInput');var content=input.value.trim();if(!content)return;fetch('/api/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({recipient_id:selectedUserId===0?null:selectedUserId,content:content})}).then(function(r){return r.json()}).then(function(result){if(result.success){input.value='';loadMessages()}});input.value=''}
function escapeHtml(text){if(!text)return'';return String(text).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;')}
document.getElementById('messageInput').addEventListener('input',function(){document.getElementById('sendBtn').disabled=!this.value.trim()});
document.getElementById('loginBtn').addEventListener('click',login);
document.getElementById('regBtn').addEventListener('click',register);
document.getElementById('logoutBtn').addEventListener('click',logout);
document.getElementById('showRegLink').addEventListener('click',showRegister);
document.getElementById('showLoginLink').addEventListener('click',showLogin);
document.getElementById('messageInput').addEventListener('keypress',function(e){if(e.key==='Enter')sendMessage()});
init();
</script>
</body>
</html>'''

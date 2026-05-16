import socket
import time

# use local loop back address by default
#CHAT_IP = '127.0.0.1'
# CHAT_IP = socket.gethostbyname(socket.gethostname())
CHAT_IP = socket.gethostbyname(socket.gethostname())

CHAT_PORT = 1112
VOICE_PORT = 1113
SERVER = (CHAT_IP, CHAT_PORT)
VOICE_SERVER = (CHAT_IP, VOICE_PORT)

menu = "\n++++ Choose one of the following commands\n \
        time    : current server time\n \
        who     : list all users and groups\n \
        c <peer>: connect to <peer> and chat\n \
        ? <term>: search your chat history for <term>\n \
        p <#>   : retrieve Shakespeare sonnet number <#>\n \
        img <prompt>: generate an AI image (OpenAI DALL-E 3)\n \
        keywords: extract keywords from chat history (Groq GPT-OSS 120B)\n \
        ttt     : start Tic Tac Toe with your current chat peer\n \
        q       : quit the chat system\n\n"

S_OFFLINE   = 0
S_CONNECTED = 1
S_LOGGEDIN  = 2
S_CHATTING  = 3

SIZE_SPEC = 5

CHAT_WAIT = 0.2

def print_state(state):
    print('**** State *****::::: ')
    if state == S_OFFLINE:
        print('Offline')
    elif state == S_CONNECTED:
        print('Connected')
    elif state == S_LOGGEDIN:
        print('Logged in')
    elif state == S_CHATTING:
        print('Chatting')
    else:
        print('Error: wrong state')

def mysend(s, msg):
    #append size to message and send it
    msg = ('0' * SIZE_SPEC + str(len(msg)))[-SIZE_SPEC:] + str(msg)
    msg = msg.encode()
    total_sent = 0
    while total_sent < len(msg) :
        sent = s.send(msg[total_sent:])
        if sent==0:
            print('server disconnected')
            break
        total_sent += sent

def myrecv(s):
    #receive size first
    size = ''
    while len(size) < SIZE_SPEC:
        text = s.recv(SIZE_SPEC - len(size)).decode()
        if not text:
            print('disconnected')
            return('')
        size += text
    size = int(size)
    #now receive message
    msg = ''
    while len(msg) < size:
        text = s.recv(size-len(msg)).decode()
        if text == b'':
            print('disconnected')
            break
        msg += text
    #print ('received '+message)
    return (msg)

def mysend_binary(s, data: bytes):
    """Send raw bytes with a 5-digit length prefix."""
    header = ('0' * SIZE_SPEC + str(len(data)))[-SIZE_SPEC:].encode()
    payload = header + data
    total_sent = 0
    while total_sent < len(payload):
        sent = s.send(payload[total_sent:])
        if sent == 0:
            break
        total_sent += sent

def myrecv_binary(s) -> bytes:
    """Receive raw bytes prefixed with a 5-digit length header."""
    header = b''
    while len(header) < SIZE_SPEC:
        chunk = s.recv(SIZE_SPEC - len(header))
        if not chunk:
            return b''
        header += chunk
    size = int(header.decode())
    data = b''
    while len(data) < size:
        chunk = s.recv(size - len(data))
        if not chunk:
            break
        data += chunk
    return data

def text_proc(text, user):
    ctime = time.strftime('%d.%m.%y,%H:%M', time.localtime())
    return('(' + ctime + ') ' + user + ' : ' + text) # message goes directly to screen

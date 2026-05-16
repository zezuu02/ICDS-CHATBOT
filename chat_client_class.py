import time
import socket
import select
import sys
import json
from chat_utils import *
import client_state_machine as csm

import threading

class Client:
    def __init__(self, args):
        self.peer = ''
        self.console_input = []
        self.state = S_OFFLINE
        self.system_msg = ''
        self.local_msg = ''
        self.peer_msg = ''
        self.args = args

    def quit(self):
        self.socket.shutdown(socket.SHUT_RDWR)
        self.socket.close()

    def get_name(self):
        return self.name

    def init_chat(self):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM )
        svr = SERVER if self.args.d == None else (self.args.d, CHAT_PORT)
        self.socket.connect(svr)
        self.sm = csm.ClientSM(self.socket)
        reading_thread = threading.Thread(target=self.read_input)
        reading_thread.daemon = True
        reading_thread.start()

    def shutdown_chat(self):
        return

    def send(self, msg):
        mysend(self.socket, msg)

    def recv(self):
        return myrecv(self.socket)

    def get_msgs(self):
        read, write, error = select.select([self.socket], [], [], 0)
        my_msg = ''
        peer_msg = []
        #peer_code = M_UNDEF    for json data, peer_code is redundant
        if len(self.console_input) > 0:
            my_msg = self.console_input.pop(0)
        if self.socket in read:
            peer_msg = self.recv()
        return my_msg, peer_msg

    def output(self):
        if len(self.system_msg) > 0:
            print(self.system_msg)
            self.system_msg = ''

    def login(self):
        my_msg, peer_msg = self.get_msgs()
        if len(my_msg) == 0:
            return False

        # First input is "l" (login) or "s" (signup)
        if not hasattr(self, '_auth_action'):
            choice = my_msg.strip().lower()
            if choice in ('l', 'login'):
                self._auth_action = 'login'
                self.system_msg += 'Username: '
            elif choice in ('s', 'signup', 'register'):
                self._auth_action = 'signup'
                self.system_msg += 'Choose a username: '
            else:
                self.system_msg += 'Please enter "l" to login or "s" to signup: '
            return False

        # Second input is the username
        if not hasattr(self, '_auth_name'):
            self._auth_name = my_msg.strip()
            self.system_msg += 'Password: '
            return False

        # Third input is the password — send to server
        password = my_msg.strip()
        action = self._auth_action
        name = self._auth_name

        msg = json.dumps({"action": action, "name": name, "password": password})
        self.send(msg)
        response = json.loads(self.recv())

        if response["status"] == 'ok':
            self.name = name
            self.state = S_LOGGEDIN
            self.sm.set_state(S_LOGGEDIN)
            self.sm.set_myname(self.name)
            label = 'Account created' if action == 'signup' else 'Welcome back'
            self.system_msg += f'{label}, {self.name}!\n'
            self.print_instructions()
            # clean up temporary auth state
            del self._auth_action, self._auth_name
            return True
        else:
            status = response["status"]
            del self._auth_action, self._auth_name
            if status == 'username taken':
                self.system_msg += 'Username already taken. Please try again.\n'
            elif status == 'no-user':
                self.system_msg += 'Username not found. Sign up first with "s".\n'
            elif status == 'wrong-password':
                self.system_msg += 'Incorrect password. Try again.\n'
            elif status == 'duplicate':
                self.system_msg += 'Already logged in from another session.\n'
            else:
                self.system_msg += f'Auth failed: {status}\n'
            return False


    def read_input(self):
        while True:
            text = sys.stdin.readline()[:-1]
            self.console_input.append(text) # no need for lock, append is thread safe

    def print_instructions(self):
        self.system_msg += menu

    def run_chat(self):
        self.init_chat()
        self.system_msg += 'Welcome to ICS Chat\n'
        self.system_msg += 'Login or signup? Enter "l" to login, "s" to signup: '
        self.output()
        while self.login() != True:
            self.output()
        self.system_msg += 'Welcome, ' + self.get_name() + '!'
        self.output()
        while self.sm.get_state() != S_OFFLINE:
            self.proc()
            self.output()
            time.sleep(CHAT_WAIT)
        self.quit()

#==============================================================================
# main processing loop
#==============================================================================
    def proc(self):
        my_msg, peer_msg = self.get_msgs()
        self.system_msg += self.sm.proc(my_msg, peer_msg)

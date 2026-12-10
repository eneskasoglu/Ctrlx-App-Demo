# SPDX-FileCopyrightText: Bosch Rexroth AG
#
# SPDX-License-Identifier: MIT

import os
import traceback

import http.server

import web.web_token

from html import escape
from urllib.parse import parse_qs, urlparse
from json import dumps, loads

import app.appdata
import app.datalayer
import app.logbook
import app.provider_nodes

data_layer: app.datalayer.DataLayer

# Set by main.py: app.provider_nodes.ProviderManager
provider_manager = None


class RequestHandler(http.server.BaseHTTPRequestHandler):
    """RequestHandler

    Args:
        http (BaseHTTPRequestHandler): request handler

    """

    # Form parameters saved server side
    # "datalayer/subscriptions/settings"
    # "framework/metrics/system/cpu-utilisation-percent"
    readPath = "datalayer/subscriptions/settings"
    readValue = ""
    readResult = ""
    readType = ""
    writePath = "sdk/py/provider/alldata/dynamic/int64"
    writeValue = "123456789"
    writeResult = ""

    def do_HEAD(self):
        """do_HEAD
        """
        return

    def get_www_file_path(self, relative_path):
        """def get_www_file_path(self, relative_path):


        Args:
            relative_path (string): relative path

        Returns:
            str: result path
        """
        # relative_path: 'www/xxx' or '/python-webserver/stylesheet.css'

        if len(relative_path) <= 0:
            relative_path = self.path

        print("get_www_file_path relative_path: %s", relative_path)

        rel_www_path = "/www/" + os.path.basename(relative_path)

        snap_path = os.getenv('SNAP')

        result_path = os.getcwd() + rel_www_path if snap_path is None else snap_path + rel_www_path

        print("get_www_file_path result_path:", result_path, flush=True)

        return result_path

    def send_response_and_header(self, response, content_type):
        """send_response_and_header

        Args:
            response (Response): Response
            content_type (str): content type
        """
        self.send_response(response)

        self.send_header('Content-type', content_type)
        self.end_headers()

    def send_file_response(self, content_type, rel_path=""):
        """send_file_response
        """
        path = self.get_www_file_path(rel_path)

        try:
            with open(path, "rb") as bufferedReader:
                self.send_response_and_header(200, content_type)
                self.wfile.write(bufferedReader.read())
        except Exception:
            print("EXCEPTION Opening and sending file:", path)
            print(traceback.format_exc(), flush=True)
            self.send_response_and_header(404, content_type)

    def send_html_file_response(self, rel_path=""):
        """send_html_file_response

        Args:
            rel_path (str, optional): path. Defaults to "".
        """
        path = self.get_www_file_path(rel_path)
        content_type = 'text/html'

        try:
            with open(path) as bufferedReader:
                self.send_response_and_header(200, content_type)
                self.wfile.write(bytes(bufferedReader.read(), 'utf-8'))
        except Exception:
            print("EXCEPTION opening and sending file:", path)
            print(traceback.format_exc(), flush=True)
            self.send_response_and_header(404, content_type)

    def do_GET(self):
        """do_GET
        """
        # GET Requests from client
        print("GET", self.path, flush=True)

        # JSON API: browse, live, subscribe, unsubscribe
        if self.path.startswith("/python-webserver/api/"):
            self.send_api_response()
            return

        # Attempt To Send Different Files
        if self.path.endswith(".png"):
            # https://www.w3schools.com/html/html_favicon.asp
            # A favicon is a small image displayed next to the page title in the browser tab.
            # Browsers are caching this file
            self.send_file_response('image/png')
            return

        # Image jpg
        if self.path.endswith(".jpg"):
            self.send_file_response('image/jpg')
            return

        # Image gif
        if self.path.endswith(".gif"):
            self.send_file_response('image/gif')
            return

        # CSS
        if self.path.endswith(".css"):
            self.send_file_response('text/css')
            return

        # JavaScript
        if self.path.endswith(".js"):
            self.send_file_response('application/javascript')
            return

        # HTML: Subscription page
        if self.path.startswith("/python-webserver/subscription?"):
            self.send_tab_page('/www/subscription.html')
            return

        # HTML: App page (Logbook + AppData)
        if self.path.startswith("/python-webserver/app?"):
            self.send_tab_page('/www/app.html')
            return

        # HTML: Provider page
        if self.path.startswith("/python-webserver/provider?"):
            self.send_tab_page('/www/provider.html')
            return

        # HTML
        if self.path.startswith("/python-webserver?token="):

            # Parsing bearer token from url
            parsedUrl = parse_qs(urlparse(self.path).query)
            token = ''
            if 'token' in parsedUrl:
                token = parsedUrl['token'][0]

            # check user permissions of token
            scopes_list = ["rexroth-device.all.rwx",
                           "rexroth-python-webserver.web.r", "rexroth-python-webserver.web.rw"]
            permissions_json = web.web_token.check_permissions(
                token, scopes_list)

            # if token is invalid
            if permissions_json is None:

                # self.write_www_file(content_type='text/html', rel_path='www/html-invalid-token.html')
                self.send_html_file_response(rel_path='www/invalid-token.html')
                return

            self.send_response_and_header(200, 'text/html')

            # Read HTML page from file and replace static with dynamic content
            path = self.get_www_file_path('/www/index.html')
            htmlX = open(path).read().replace('$(token)', token)

            # Enable/disable HTML objects according permissions
            permissions_read = permissions_json['rexroth-device.all.rwx'] or permissions_json[
                'rexroth-python-webserver.web.rw'] or permissions_json['rexroth-python-webserver.web.r']
            permissions_write = permissions_json['rexroth-device.all.rwx'] or permissions_json['rexroth-python-webserver.web.rw']
            htmlX = htmlX.replace(
                '$(permissions_read_text)', '' if permissions_read else "'disabled'")  # Text must be surrounded by ' '
            htmlX = htmlX.replace(
                '$(permissions_write_text)', '' if permissions_write else "'disabled'")  # Text must be surrounded by ' '

            # Set read content
            # escape: values like ["Red", "Green"] or <text> must not break the HTML
            htmlX = htmlX.replace('$(Server.readPath)',
                                  escape(str(RequestHandler.readPath)))
            htmlX = htmlX.replace('$(Server.readValue)',
                                  escape(str(RequestHandler.readValue)))
            htmlX = htmlX.replace('$(Server.readResult)',
                                  escape(str(RequestHandler.readResult)))
            htmlX = htmlX.replace('$(Server.readType)',
                                  escape(str(RequestHandler.readType)))

            htmlX = htmlX.replace('$(Server.writePath)',
                                  escape(str(RequestHandler.writePath)))
            htmlX = htmlX.replace('$(Server.writeValue)',
                                  escape(str(RequestHandler.writeValue)))
            htmlX = htmlX.replace('$(Server.writeResult)',
                                  escape(str(RequestHandler.writeResult)))

            # Show permissions: 'True' or 'False'
            htmlX = htmlX.replace('$(permissions_rwx)', str(
                permissions_json['rexroth-device.all.rwx']))
            htmlX = htmlX.replace('$(permissions_rw)', str(
                permissions_json['rexroth-python-webserver.web.rw']))
            htmlX = htmlX.replace('$(permissions_r)', str(
                permissions_json['rexroth-python-webserver.web.r']))

            self.wfile.write(htmlX.encode("utf-8"))
            return

        self.send_response(404)

    def get_token_permissions(self):
        """get_token_permissions

        Returns:
            dict: parsed query parameters
            str: token
            dict: permissions of the token or None if the token is invalid
        """
        parsedUrl = parse_qs(urlparse(self.path).query)
        token = parsedUrl['token'][0] if 'token' in parsedUrl else ''

        scopes_list = ["rexroth-device.all.rwx",
                       "rexroth-python-webserver.web.r", "rexroth-python-webserver.web.rw"]
        permissions_json = web.web_token.check_permissions(token, scopes_list)
        return parsedUrl, token, permissions_json

    def send_json_response(self, status, data):
        """send_json_response

        Args:
            status (int): HTTP status
            data (dict): JSON content
        """
        self.send_response_and_header(status, 'application/json')
        self.wfile.write(dumps(data).encode("utf-8"))

    def send_api_response(self):
        """send_api_response

        GET /python-webserver/api/browse?token=...&path=...       child node names
        GET /python-webserver/api/live?token=...                  latest subscribed values
        GET /python-webserver/api/subscribe?token=...&path=...    add node to subscription
        GET /python-webserver/api/unsubscribe?token=...&path=...  remove node from subscription
        GET /python-webserver/api/appdata/load?token=...          stored application data
        """
        parsedUrl, _, permissions_json = self.get_token_permissions()
        if permissions_json is None or not any(permissions_json.values()):
            self.send_json_response(403, {'result': 'PERMISSION_DENIED'})
            return

        api = urlparse(self.path).path
        path = parsedUrl['path'][0] if 'path' in parsedUrl else ''

        if api.endswith("/browse"):
            result, nodes = data_layer.browse_node(path)
            self.send_json_response(200, {'result': result.name, 'nodes': nodes})
            return

        if api.endswith("/live"):
            self.send_json_response(200, {'result': 'OK', 'values': data_layer.get_live_values()})
            return

        if api.endswith("/unsubscribe"):
            result = data_layer.unsubscribe_node(path)
            self.send_json_response(200, {'result': result.name})
            return

        if api.endswith("/subscribe"):
            if len(path.strip("/")) <= 0:
                self.send_json_response(200, {'result': 'INVALID_ADDRESS'})
                return
            result = data_layer.subscribe_node(path)
            self.send_json_response(200, {'result': result.name})
            return

        if api.endswith("/appdata/load"):
            result, data = app.appdata.load()
            self.send_json_response(200, {'result': result, 'data': data,
                                          'file': app.appdata.storage_file()})
            return

        if api.endswith("/provider/list"):
            if provider_manager is None or not provider_manager.is_connected():
                self.send_json_response(200, {'result': 'PROVIDER_NOT_CONNECTED', 'nodes': [], 'types': []})
                return
            self.send_json_response(200, {
                'result': 'OK',
                'root': app.provider_nodes.ROOT,
                'nodes': provider_manager.list_nodes(),
                'types': [t.name for t in app.provider_nodes.CREATABLE_TYPES],
            })
            return

        self.send_json_response(404, {'result': 'NOT_FOUND'})

    @staticmethod
    def has_write_permission(permissions_json):
        """True if the token allows write commands"""
        return permissions_json is not None and (
            permissions_json['rexroth-device.all.rwx'] or permissions_json['rexroth-python-webserver.web.rw'])

    def send_api_post_response(self):
        """send_api_post_response

        JSON body, write permission required
        POST /python-webserver/api/log?token=...           {"level": "info", "message": "..."}
        POST /python-webserver/api/appdata/save?token=...  {"note": "...", "secretNumber": "..."}
        """
        _, _, permissions_json = self.get_token_permissions()
        if not self.has_write_permission(permissions_json):
            self.send_json_response(403, {'result': 'PERMISSION_DENIED'})
            return

        try:
            content_length = int(self.headers.get('Content-Length', 0))
            body = loads(self.rfile.read(content_length).decode("utf-8") or "{}")
        except ValueError:
            self.send_json_response(400, {'result': 'INVALID_JSON'})
            return
        if not isinstance(body, dict):
            self.send_json_response(400, {'result': 'INVALID_JSON'})
            return

        api = urlparse(self.path).path

        if api.endswith("/log"):
            result = app.logbook.write(body.get('level', ''), body.get('message', ''))
            self.send_json_response(200, {'result': result})
            return

        if api.endswith("/appdata/save"):
            result, data = app.appdata.save(body)
            if result == "OK" and provider_manager is not None:
                provider_manager.update_appdata_nodes(data)
            self.send_json_response(200, {'result': result, 'data': data,
                                          'file': app.appdata.storage_file()})
            return

        if api.endswith("/provider/create") or api.endswith("/provider/remove"):
            if provider_manager is None:
                self.send_json_response(200, {'result': 'PROVIDER_NOT_CONNECTED'})
                return
            if api.endswith("/create"):
                result = provider_manager.create_node(
                    body.get('address', ''), body.get('type', ''), body.get('value', ''),
                    body.get('writable', True) is True, body.get('persistent', False) is True)
            else:
                result = provider_manager.remove_node(body.get('address', ''))
            self.send_json_response(200, {'result': result})
            return

        self.send_json_response(404, {'result': 'NOT_FOUND'})

    def send_tab_page(self, rel_path):
        """send_tab_page: HTML page with $(token) and permission placeholders

        Args:
            rel_path (str): '/www/xxx.html'
        """
        _, token, permissions_json = self.get_token_permissions()

        # if token is invalid
        if permissions_json is None:
            self.send_html_file_response(rel_path='www/invalid-token.html')
            return

        permissions_read = any(permissions_json.values())
        permissions_write = self.has_write_permission(permissions_json)

        self.send_response_and_header(200, 'text/html')

        path = self.get_www_file_path(rel_path)
        htmlX = open(path).read().replace('$(token)', token)
        htmlX = htmlX.replace(
            '$(permissions_read_text)', '' if permissions_read else "'disabled'")  # Text must be surrounded by ' '
        htmlX = htmlX.replace(
            '$(permissions_write_text)', '' if permissions_write else "'disabled'")  # Text must be surrounded by ' '

        self.wfile.write(htmlX.encode("utf-8"))

    def do_POST(self):
        """do_POST
        """
        # JSON API: log, appdata/save
        if self.path.startswith("/python-webserver/api/"):
            self.send_api_post_response()
            return

        # Get the size of data
        content_length = int(self.headers['Content-Length'])
        content = self.rfile.read(content_length).decode("utf-8")
        # parse_qs decodes the form itself (%2C -> ',', + -> ' ').
        # Decoding before would break values containing & % + or =.
        # keep_blank_values: an empty string can be written to STRING nodes.
        data = parse_qs(content, keep_blank_values=True)

        print("POST", str(data), flush=True)

        # Evaluate post data
        if data['submit'][0] == 'Read Value':

            if 'node' in data:
                RequestHandler.readPath = data['node'][0]

                # ctrlX Data Layer access
                RequestHandler.readResult, RequestHandler.readValue = data_layer.read_node(
                    RequestHandler.readPath)
                RequestHandler.readType = data_layer.last_read_type

            else:
                RequestHandler.readValue = ''
                RequestHandler.readType = ''
                RequestHandler.readResult = 'INVALID NODE'

        if data['submit'][0] == 'Write Value':

            if 'node' in data and 'value' in data:
                RequestHandler.writePath = data['node'][0]
                RequestHandler.writeValue = data['value'][0]

                # ctrlX Data Layer access
                RequestHandler.writeResult = data_layer.write_node(
                    RequestHandler.writePath, RequestHandler.writeValue)

            else:
                RequestHandler.writeValue = ''
                RequestHandler.writeResult = 'INVALID NODE'

        self.send_response(303)
        self.send_header('Content-type', 'text/html')
        self.send_header('Location', self.path)
        self.end_headers()

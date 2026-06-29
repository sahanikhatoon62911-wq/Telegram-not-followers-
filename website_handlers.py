import requests
from bs4 import BeautifulSoup
import time
import json
from fake_useragent import UserAgent
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from typing import Tuple, Optional

class WebsiteHandler:
    def __init__(self):
        self.ua = UserAgent()
        self.headers = {
            "User-Agent": self.ua.chrome,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Connection": "keep-alive",
            "X-Requested-With": "XMLHttpRequest"
        }

    def create_session(self):
        session = requests.Session()
        session.headers.update(self.headers)
        retries = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
        session.mount("https://", HTTPAdapter(max_retries=retries))
        return session

    def _login_impl(self, base_url: str, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        session = self.create_session()
        login_url = f"{base_url}/login"

        try:
            login_page = session.get(login_url, headers=self.headers, timeout=30)
            if login_page.status_code != 200:
                return None, f"Login page failed: {login_page.status_code}", None

            soup = BeautifulSoup(login_page.text, "html.parser")
            form = soup.find("form")
            if not form:
                return None, "Login form not found", None

            login_data = {
                "username": username,
                "password": password,
            }

            for input_field in form.find_all("input"):
                if input_field.get("name") and input_field.get("type") == "hidden":
                    login_data[input_field.get("name")] = input_field.get("value")

            form_action = form.get("action") or login_url
            if not form_action.startswith("http"):
                form_action = base_url + form_action

            login_post = session.post(form_action, data=login_data, headers=self.headers, timeout=30, allow_redirects=True)

            try:
                login_response = json.loads(login_post.text)
                if "Güvenliksiz giriş tespit edildi" in login_response.get("error", "") or "Unsecured login detected" in login_response.get("error", ""):
                    return None, "Unsecured login detected - manual approval required", None
                elif login_response.get("status") == "success":
                    redirect_url = login_response.get("returnUrl")
                    if redirect_url:
                        redirected_page = session.get(base_url + redirect_url, headers=self.headers, timeout=30)
                        soup = BeautifulSoup(redirected_page.text, "html.parser")
                        if (
                            "Hoşgeldiniz" in redirected_page.text
                            or "panel" in redirected_page.url.lower()
                            or soup.find("a", href=True, string=lambda t: t and "Çıkış" in t)
                        ):
                            credits = self._fetch_credits_impl(session, base_url)
                            return session, None, credits
                        else:
                            return None, "Login failed after redirect", None
                    else:
                        return None, "Redirect URL not found", None
                else:
                    return None, f"Login failed: {login_response.get('message', 'Unknown error')}", None
            except json.JSONDecodeError:
                if "Kullanıcı adı veya şifre hatalı" in login_post.text:
                    return None, "Username or password incorrect", None
                elif "Hesabınız askıya alınmıştır" in login_post.text:
                    return None, "Account suspended", None
                elif "Güvenlik kodu" in login_post.text or "captcha" in login_post.text.lower():
                    return None, "Captcha required", None
                else:
                    return None, "Login failed - unknown error", None

        except Exception as e:
            return None, f"Login error: {str(e)}", None

    def _fetch_credits_impl(self, session: requests.Session, base_url: str) -> Optional[int]:
        try:
            response = session.get(f"{base_url}/tools", headers=self.headers, timeout=30)
            if response.status_code != 200:
                return None

            soup = BeautifulSoup(response.text, "html.parser")
            credits_element = soup.find("span", {"id": "takipKrediCount"})
            if credits_element:
                return int(credits_element.text)
            return None
        except Exception:
            return None

    def _send_followers_impl(self, session: requests.Session, base_url: str, target_username: str) -> Tuple[bool, str]:
        try:
            follower_send_url = f"{base_url}/tools/send-follower"

            response = session.get(follower_send_url, timeout=30)
            if response.status_code != 200:
                return False, f"Follower page failed: {response.status_code}"

            soup = BeautifulSoup(response.text, "html.parser")
            form = soup.find("form", {"method": "post", "action": "?formType=findUserID"})
            if not form:
                return False, "User form not found"

            find_user_data = {"username": target_username}
            response = session.post(follower_send_url + "?formType=findUserID",
                                     data=find_user_data, timeout=30, allow_redirects=True)

            if response.status_code != 200:
                return False, "User not found"

            user_id = response.url.split("/")[-1]
            if not user_id.isdigit():
                return False, "UserID extraction failed"

            final_send_url = f"{base_url}/tools/send-follower/{user_id}"
            response = session.get(final_send_url, timeout=30)
            if response.status_code != 200:
                return False, "Final page failed"

            soup = BeautifulSoup(response.text, "html.parser")
            form = soup.find("form", {"id": "formTakip"})
            if not form:
                return False, "Final form not found"

            send_data = {
                "adet": "50",
                "userID": user_id,
                "userName": target_username,
            }

            headers = self.headers.copy()
            headers["Accept"] = "application/json"

            response = session.post(final_send_url + "?formType=send",
                                    data=send_data, headers=headers, timeout=30)

            if response.status_code != 200:
                return False, "Send request failed"

            try:
                response_json = json.loads(response.text)
                if response_json.get("status") == "success":
                    return True, "Followers sent successfully"
                else:
                    return False, response_json.get("message", "Unknown error")
            except json.JSONDecodeError:
                return False, "Invalid response format"

        except Exception as e:
            return False, f"Send error: {str(e)}"


class TakipciGirHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcigir.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciKraliHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcikrali.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciZenHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcizen.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciKingHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipciking.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciTimeHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcitime.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciBaseHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcibase.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class CanliTakipciHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://canlitakipci.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipStarHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipstar.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciKutusuHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcikutusu.com"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciMxHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcimx.net"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class TakipciTimeNetHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://takipcitime.net"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)


class InstamodaHandler(WebsiteHandler):
    def __init__(self):
        super().__init__()
        self.base_url = "https://instamoda.org"

    def login(self, username: str, password: str) -> Tuple[Optional[requests.Session], Optional[str], Optional[int]]:
        return self._login_impl(self.base_url, username, password)

    def fetch_credits(self, session: requests.Session) -> Optional[int]:
        return self._fetch_credits_impl(session, self.base_url)

    def send_followers(self, session: requests.Session, target_username: str) -> Tuple[bool, str]:
        return self._send_followers_impl(session, self.base_url, target_username)

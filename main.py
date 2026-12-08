# -*- coding: utf8 -*-
import math
import logging
from logging.handlers import RotatingFileHandler
import sys
import traceback
from datetime import datetime
import pytz
import uuid

import json
import random
import re
import time
import os

from util.aes_help import encrypt_data, decrypt_data
import util.zepp_helper as zeppHelper
import util.push_util as push_util

try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
except ImportError:
    pass

logger = logging.getLogger("mimotion")


class BeijingFormatter(logging.Formatter):
    """Log formatter using Asia/Shanghai (UTC+8) timestamps."""

    def converter(self, timestamp):
        tz = pytz.timezone("Asia/Shanghai")
        return datetime.fromtimestamp(timestamp, tz=tz).timetuple()


def setup_logging(log_dir="logs"):
    """Configure stdout and optional rotating file logging."""
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = BeijingFormatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    log_dir = (log_dir or "").strip()
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        file_handler = RotatingFileHandler(
            os.path.join(log_dir, "mimotion.log"),
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)


# 获取默认值转int
def get_int_value_default(_config: dict, _key, default):
    val = _config.get(_key)
    if val is None or str(val).strip() == "":
        _config[_key] = default
        return int(default)
    return int(val)


# 获取当前时间对应的最大和最小步数
def get_min_max_by_time(hour=None, minute=None):
    min_step = get_int_value_default(config, 'MIN_STEP', 18000)
    max_step = get_int_value_default(config, 'MAX_STEP', 25000)
    use_time_scale = str(config.get("USE_TIME_SCALE", "True")).strip().lower()
    if use_time_scale in ("false", "0", "no"):
        return min_step, max_step
    if hour is None:
        hour = time_bj.hour
    if minute is None:
        minute = time_bj.minute
    time_rate = min((hour * 60 + minute) / (22 * 60), 1)
    return int(time_rate * min_step), int(time_rate * max_step)


# 虚拟ip地址
def fake_ip():
    # 随便找的国内IP段：223.64.0.0 - 223.117.255.255
    return f"{223}.{random.randint(64, 117)}.{random.randint(0, 255)}.{random.randint(0, 255)}"


# 账号脱敏
def desensitize_user_name(user):
    if len(user) <= 8:
        ln = max(math.floor(len(user) / 3), 1)
        return f'{user[:ln]}***{user[-ln:]}'
    return f'{user[:3]}****{user[-4:]}'


# 获取北京时间
def get_beijing_time():
    target_timezone = pytz.timezone('Asia/Shanghai')
    # 获取当前时间
    return datetime.now().astimezone(target_timezone)


# 格式化时间
def format_now():
    return get_beijing_time().strftime("%Y-%m-%d %H:%M:%S")


# 获取时间戳
def get_time():
    current_time = get_beijing_time()
    return "%.0f" % (current_time.timestamp() * 1000)


# 获取登录code
def get_access_token(location):
    code_pattern = re.compile("(?<=access=).*?(?=&)")
    result = code_pattern.findall(location)
    if result is None or len(result) == 0:
        return None
    return result[0]


def get_error_code(location):
    code_pattern = re.compile("(?<=error=).*?(?=&)")
    result = code_pattern.findall(location)
    if result is None or len(result) == 0:
        return None
    return result[0]


class MiMotionRunner:
    def __init__(self, _user, _passwd):
        self.user_id = None
        self.device_id = str(uuid.uuid4())
        user = str(_user)
        password = str(_passwd)
        self.invalid = False
        self.log_str = ""
        if user == '' or password == '':
            self.error = "用户名或密码填写有误！"
            self.invalid = True
            pass
        self.password = password
        if (user.startswith("+86")) or "@" in user:
            user = user
        else:
            user = "+86" + user
        if user.startswith("+86"):
            self.is_phone = True
        else:
            self.is_phone = False
        self.user = user
        # self.fake_ip_addr = fake_ip()
        # self.log_str += f"创建虚拟ip地址：{self.fake_ip_addr}\n"

    # 登录
    def login(self):
        user_token_info = user_tokens.get(self.user)
        if user_token_info is not None:
            access_token = user_token_info.get("access_token")
            login_token = user_token_info.get("login_token")
            app_token = user_token_info.get("app_token")
            self.device_id = user_token_info.get("device_id")
            self.user_id = user_token_info.get("user_id")
            if self.device_id is None:
                self.device_id = str(uuid.uuid4())
                user_token_info["device_id"] = self.device_id
            ok, msg = zeppHelper.check_app_token(app_token)
            if ok:
                self.log_str += "使用加密保存的app_token\n"
                return app_token
            else:
                self.log_str += f"app_token失效 重新获取 last grant time: {user_token_info.get('app_token_time')}\n"
                # 检查login_token是否可用
                app_token, msg = zeppHelper.grant_app_token(login_token)
                if app_token is None:
                    self.log_str += f"login_token 失效 重新获取 last grant time: {user_token_info.get('login_token_time')}\n"
                    login_token, app_token, user_id, msg = zeppHelper.grant_login_tokens(access_token, self.device_id,
                                                                                         self.is_phone)
                    if login_token is None:
                        self.log_str += f"access_token 已失效：{msg} last grant time:{user_token_info.get('access_token_time')}\n"
                    else:
                        user_token_info["login_token"] = login_token
                        user_token_info["app_token"] = app_token
                        user_token_info["user_id"] = user_id
                        user_token_info["login_token_time"] = get_time()
                        user_token_info["app_token_time"] = get_time()
                        self.user_id = user_id
                        return app_token
                else:
                    self.log_str += "重新获取app_token成功\n"
                    user_token_info["app_token"] = app_token
                    user_token_info["app_token_time"] = get_time()
                    return app_token

        # access_token 失效 或者没有保存加密数据
        access_token, msg = zeppHelper.login_access_token(self.user, self.password)
        if access_token is None:
            self.log_str += "登录获取accessToken失败：%s" % msg
            return None
        # print(f"device_id:{self.device_id} isPhone: {self.is_phone}")
        login_token, app_token, user_id, msg = zeppHelper.grant_login_tokens(access_token, self.device_id,
                                                                             self.is_phone)
        if login_token is None:
            self.log_str += f"登录提取的 access_token 无效：{msg}"
            return None

        user_token_info = dict()
        user_token_info["access_token"] = access_token
        user_token_info["login_token"] = login_token
        user_token_info["app_token"] = app_token
        user_token_info["user_id"] = user_id
        # 记录token获取时间
        user_token_info["access_token_time"] = get_time()
        user_token_info["login_token_time"] = get_time()
        user_token_info["app_token_time"] = get_time()
        if self.device_id is None:
            self.device_id = uuid.uuid4()
        user_token_info["device_id"] = self.device_id
        user_tokens[self.user] = user_token_info
        return app_token

    # 主函数
    def login_and_post_step(self, min_step, max_step):
        if self.invalid:
            return "账号或密码配置有误", False
        app_token = self.login()
        if app_token is None:
            return "登陆失败！", False

        step = str(random.randint(min_step, max_step))
        self.log_str += f"已设置为随机步数范围({min_step}~{max_step}) 随机值:{step}\n"
        
        user_token_info = user_tokens.get(self.user, {})
        bound_device_id = user_token_info.get("bound_device_id")
        if not bound_device_id and self.user_id:
            bound_device_id = zeppHelper.get_user_device_id(app_token, self.user_id)
            if bound_device_id:
                user_token_info["bound_device_id"] = bound_device_id
                user_tokens[self.user] = user_token_info
                self.log_str += f"查找到已绑定设备ID: {bound_device_id}\n"

        ok, msg = zeppHelper.post_fake_brand_data(step, app_token, self.user_id, device_id=bound_device_id)
        return f"修改步数（{step}）[" + msg + "]", ok


def run_single_account(total, idx, user_mi, passwd_mi):
    idx_info = ""
    if idx is not None:
        idx_info = f"[{idx + 1}/{total}]"
    log_str = f"[{format_now()}]\n{idx_info}账号：{desensitize_user_name(user_mi)}\n"
    last_msg = "未知错误"
    exec_result = {"user": user_mi, "success": False, "msg": last_msg}

    for attempt in range(1, max_retries + 1):
        try:
            runner = MiMotionRunner(user_mi, passwd_mi)
            exec_msg, success = runner.login_and_post_step(min_step, max_step)
            if runner.log_str:
                log_str += f"[尝试 {attempt}/{max_retries}]\n{runner.log_str}"
            if success:
                log_str += f"{exec_msg}\n"
                exec_result = {"user": user_mi, "success": True, "msg": exec_msg}
                break
            if runner.invalid:
                log_str += f"{exec_msg}\n"
                exec_result = {"user": user_mi, "success": False, "msg": exec_msg}
                break
            last_msg = exec_msg
            logger.warning(f"{idx_info}账号 {desensitize_user_name(user_mi)} 第 {attempt}/{max_retries} 次尝试失败：{exec_msg}")
        except Exception:
            tb = traceback.format_exc()
            log_str += f"[尝试 {attempt}/{max_retries}] 执行异常:\n{tb}\n"
            last_msg = f"执行异常:{tb}"
            logger.warning(f"{idx_info}账号 {desensitize_user_name(user_mi)} 第 {attempt}/{max_retries} 次尝试异常")

        if attempt < max_retries:
            sleep_sec = retry_delay * attempt
            logger.info(f"{idx_info}等待 {sleep_sec} 秒后进行第 {attempt + 1}/{max_retries} 次重试...")
            time.sleep(sleep_sec)
    else:
        log_str += f"{last_msg}\n"
        exec_result = {"user": user_mi, "success": False, "msg": last_msg}

    if exec_result["success"]:
        logger.info(log_str.rstrip())
    else:
        logger.error(log_str.rstrip())
    return exec_result


def execute():
    user_list = users.split('#')
    passwd_list = passwords.split('#')
    exec_results = []
    if len(user_list) == len(passwd_list):
        idx, total = 0, len(user_list)
        if use_concurrent:
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                exec_results = executor.map(lambda x: run_single_account(total, x[0], *x[1]),
                                            enumerate(zip(user_list, passwd_list)))
        else:
            for user_mi, passwd_mi in zip(user_list, passwd_list):
                exec_results.append(run_single_account(total, idx, user_mi, passwd_mi))
                idx += 1
                if idx < total:
                    # 每个账号之间间隔一定时间请求一次，避免接口请求过于频繁导致异常
                    time.sleep(sleep_seconds)
        if encrypt_support:
            persist_user_tokens(token_data_path)
        success_count = 0
        push_results = []
        for result in exec_results:
            push_results.append(result)
            if result['success'] is True:
                success_count += 1
        summary = f"执行账号总数{total}，成功：{success_count}，失败：{total - success_count}"
        logger.info(summary)
        push_util.push_results(push_results, f"\n{summary}", push_config)
        if success_count < total:
            logger.error("存在执行失败的账号，退出码设为 1")
            sys.exit(1)
    else:
        logger.error(f"账号数长度[{len(user_list)}]和密码数长度[{len(passwd_list)}]不匹配，跳过执行")
        sys.exit(1)


def prepare_user_tokens(data_path="encrypted_tokens.data") -> dict:
    if os.path.exists(data_path):
        with open(data_path, 'rb') as f:
            data = f.read()
        try:
            decrypted_data = decrypt_data(data, aes_key, None)
            # 假设原始明文为 UTF-8 编码文本
            return json.loads(decrypted_data.decode('utf-8', errors='strict'))
        except:
            logger.warning("密钥不正确或者加密内容损坏 放弃token")
            return dict()
    else:
        return dict()


def persist_user_tokens(data_path="encrypted_tokens.data"):
    parent_dir = os.path.dirname(data_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    origin_str = json.dumps(user_tokens, ensure_ascii=False)
    cipher_data = encrypt_data(origin_str.encode("utf-8"), aes_key, None)
    with open(data_path, 'wb') as f:
        f.write(cipher_data)
        f.flush()
        f.close()


if __name__ == "__main__":
    # 北京时间
    time_bj = get_beijing_time()
    config = dict()
    if "CONFIG" in os.environ:
        try:
            config = dict(json.loads(os.environ.get("CONFIG")))
        except:
            setup_logging(os.environ.get("LOG_DIR", "logs"))
            logger.error("CONFIG格式不正确，请检查Secret配置，请严格按照JSON格式：使用双引号包裹字段和值，逗号不能多也不能少")
            logger.error(traceback.format_exc())
            sys.exit(1)
    elif "USER" in os.environ and "PWD" in os.environ:
        config = {
            "USER": os.environ.get("USER"),
            "PWD": os.environ.get("PWD"),
            "MIN_STEP": os.environ.get("MIN_STEP", "18000"),
            "MAX_STEP": os.environ.get("MAX_STEP", "25000"),
            "USE_TIME_SCALE": os.environ.get("USE_TIME_SCALE", "True"),
            "MAX_RETRIES": os.environ.get("MAX_RETRIES", "3"),
            "RETRY_DELAY": os.environ.get("RETRY_DELAY", "15"),
            "LOG_DIR": os.environ.get("LOG_DIR", "logs"),
            "TOKEN_DATA_PATH": os.environ.get("TOKEN_DATA_PATH", "encrypted_tokens.data"),
            "PUSH_PLUS_TOKEN": os.environ.get("PUSH_PLUS_TOKEN", ""),
            "PUSH_PLUS_HOUR": os.environ.get("PUSH_PLUS_HOUR", ""),
            "PUSH_PLUS_MAX": os.environ.get("PUSH_PLUS_MAX", "30"),
            "PUSH_WECHAT_WEBHOOK_KEY": os.environ.get("PUSH_WECHAT_WEBHOOK_KEY", ""),
            "TELEGRAM_BOT_TOKEN": os.environ.get("TELEGRAM_BOT_TOKEN", ""),
            "TELEGRAM_CHAT_ID": os.environ.get("TELEGRAM_CHAT_ID", ""),
            "SLEEP_GAP": os.environ.get("SLEEP_GAP", "5"),
            "USE_CONCURRENT": os.environ.get("USE_CONCURRENT", "False")
        }
    else:
        setup_logging(os.environ.get("LOG_DIR", "logs"))
        logger.error("未配置CONFIG或USER/PWD环境变量，无法执行。请在本地创建.env文件或配置环境变量。")
        sys.exit(1)

    log_dir = config.get("LOG_DIR") if "LOG_DIR" in config else os.environ.get("LOG_DIR", "logs")
    setup_logging(log_dir)

    token_data_path = (
        config.get("TOKEN_DATA_PATH")
        or os.environ.get("TOKEN_DATA_PATH")
        or "encrypted_tokens.data"
    ).strip() or "encrypted_tokens.data"

    encrypt_support = False
    user_tokens = dict()
    if os.environ.__contains__("AES_KEY") is True:
        aes_key = os.environ.get("AES_KEY")
        if aes_key is not None:
            aes_key = aes_key.encode('utf-8')
            if len(aes_key) == 16:
                encrypt_support = True
        if encrypt_support:
            user_tokens = prepare_user_tokens(token_data_path)
        else:
            logger.warning("AES_KEY未设置或者无效 无法使用加密保存功能")

    # region 初始化参数
    # 创建推送配置对象
    push_config = push_util.PushConfig(
        push_plus_token=config.get('PUSH_PLUS_TOKEN'),
        push_plus_hour=config.get('PUSH_PLUS_HOUR'),
        push_plus_max=get_int_value_default(config, 'PUSH_PLUS_MAX', 30),
        push_wechat_webhook_key=config.get('PUSH_WECHAT_WEBHOOK_KEY'),
        telegram_bot_token=config.get('TELEGRAM_BOT_TOKEN'),
        telegram_chat_id=config.get('TELEGRAM_CHAT_ID'),
        dingtalk_webhook=config.get('DINGTALK_WEBHOOK'),
        dingtalk_secret=config.get('DINGTALK_SECRET')
    )
    sleep_seconds = config.get('SLEEP_GAP')
    if sleep_seconds is None or sleep_seconds == '':
        sleep_seconds = 5
    sleep_seconds = float(sleep_seconds)
    max_retries = max(1, get_int_value_default(config, 'MAX_RETRIES', 3))
    retry_delay_raw = config.get('RETRY_DELAY')
    retry_delay = float(retry_delay_raw) if retry_delay_raw not in (None, '') else 15.0
    users = config.get('USER')
    passwords = config.get('PWD')
    if users is None or passwords is None:
        logger.error("未正确配置账号密码，无法执行")
        sys.exit(1)
    min_step, max_step = get_min_max_by_time()
    use_concurrent = config.get('USE_CONCURRENT')
    if use_concurrent is not None and use_concurrent == 'True':
        use_concurrent = True
    else:
        logger.info(f"多账号执行间隔：{sleep_seconds}s，重试次数：{max_retries}，步数范围：{min_step}~{max_step}")
        use_concurrent = False
    # endregion
    execute()

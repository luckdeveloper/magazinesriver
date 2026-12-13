import os
import re
import sys
import subprocess
from datetime import datetime, timedelta

# 杂志配置信息
MAGZINES = {
    "ny": {
        "id": "ny",
        "name": "The New Yorker Magazine",
        "recipe": "The New Yorker Magazine",
        "folder": "the_new_yorker",
        "date_regex": r"magazine/\K\d{4}/\d{2}/\d{2}", # 从日志提取
    },
    "te": {
        "id": "te",
        "name": "The Economist",
        "recipe": "The Economist",
        "folder": "the_economist",
        "date_regex": r"images/\K(\d{8})", # 从日志提取
        "credentials": True,               # 上游配方要求订阅账号（登录失败会直接报错）
    },
    "tm": {
        "id": "tm",
        "name": "TIME Magazine",
        "recipe": "TIME Magazine",
        "folder": "time_magzine",
        "date_regex": r"TIM\K(\d{6})", # 从日志提取
    },
    # ===== 新增 Nature 配置 =====
    "na": {
        "id": "na",
        "name": "Nature",
        "recipe": "nature",              # 对应根目录的 nature.recipe 文件
        "folder": "nature",
        "date_regex": None,              # Nature 的日期从日志中提取方式不同，使用备用方法
    },
    "ns": {
        "id": "ns",
        "name": "New Scientist",
        "recipe": "new_scientist",       # 对应根目录的 new_scientist.recipe 文件
        "folder": "new_scientist",
        "date_regex": None,              # 日期由配方从当期页面读取并写进标题
    },
    "sa": {
        "id": "sa",
        "name": "Scientific American",
        "recipe": "Scientific American",
        "folder": "scientific_american",
        "date_regex": None,              # 标题形如 "[December 2026]"，按月命名
    },
    "fp": {
        "id": "fp",
        "name": "Foreign Policy",
        "recipe": "Foreign Policy",
        "folder": "foreign_policy",
        "date_regex": None,
    },
    "hm": {
        "id": "hm",
        "name": "Harper's Magazine",
        # 内置标题用的是弯引号 U+2019，必须逐字一致
        "recipe": "Harper\u2019s Magazine",
        "folder": "harpers",
        "date_regex": None,
    },
    "mt": {
        "id": "mt",
        "name": "MIT Technology Review",
        "recipe": "MIT Technology Review Magazine",
        "folder": "mit_technology_review",
        "date_regex": None,
    },
}

# 针对不同杂志的特殊参数映射
RECIPE_OPTIONS = {
    "te": "date",
    "ny": "date",
    "tm": "edition",
    "ns": "issue",   # New Scientist：期号编号或期号页面 URL（留空抓当期）
    "sa": "issue_url",  # Scientific American：期号页面 URL（留空抓当期）
    "fp": "issue",      # Foreign Policy：期号 ID，例如 411131563
    "hm": "date",       # Harper's：归档路径里的日期，例如 2026/12
    "mt": "issue_url",  # MIT Technology Review：期号页面 URL（留空抓当期）
    # Nature 不添加 date 参数，让它自动抓取最新一期
}

BOOKS_DIR = "converted_ebooks"

def extract_date_from_output(output, mag_id):
    config = MAGZINES[mag_id]
    regex = config.get("date_regex")
    if not regex:
        return None
    
    # 查找匹配项
    # Note: re doesn't support \K, so we adapt
    if mag_id == "ny":
        match = re.search(r"magazine/(\d{4})/(\d{2})/(\d{2})", output)
        if match:
            return "".join(match.groups())
    elif mag_id == "te":
        match = re.search(r"images/(\d{8})", output)
        if match:
            return match.group(1)
    elif mag_id == "tm":
        match = re.search(r"TIM(\d{6})", output)
        if match:
            return f"20{match.group(1)}"
            
    return None

# 期号日期在文本中的两种写法：
#   1) "[Month DD, YYYY]" / "[Month DD]"（配方通过 title/timefmt 写进标题）
#   2) ISO 风格的 "YYYY-MM-DD"（例如 ebook-meta 的 Published 字段）
DATE_BRACKET_REGEX = re.compile(r"\[([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,\s*(\d{4}))?\]")
DATE_ISO_REGEX = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")
# 月刊的标题只写年月，例如 Scientific American / Harper's 的 "[December 2026]"
DATE_MONTH_YEAR_REGEX = re.compile(r"\[([A-Za-z]+)\.?\s+(\d{4})\]")

def extract_bracket_date(text):
    # 从 "[Month DD, YYYY]" / "[Month DD]" 提取（配方通过 title/timefmt 写进标题）
    if not text:
        return None
    match = DATE_BRACKET_REGEX.search(text)
    if match:
        month_str, day_str, year_str = match.groups()
        try:
            month = datetime.strptime(month_str[:3], "%b").month
            day = int(day_str)
        except ValueError:
            return None
        if not 1 <= day <= 31:
            return None
        year = int(year_str) if year_str else datetime.now().year
        return f"{year:04d}{month:02d}{day:02d}"

    # 月刊只有年月：记到当月 1 日，保证同一期永远得到同一个 tag
    match = DATE_MONTH_YEAR_REGEX.search(text)
    if match:
        month_str, year_str = match.groups()
        try:
            month = datetime.strptime(month_str[:3], "%b").month
        except ValueError:
            return None
        return f"{int(year_str):04d}{month:02d}01"
    return None

def extract_iso_date(text):
    # 从 "YYYY-MM-DD"（兼容 "YYYY/MM/DD"）提取
    if not text:
        return None
    match = DATE_ISO_REGEX.search(text)
    if not match:
        return None
    year, month, day = (int(x) for x in match.groups())
    try:
        datetime(year, month, day)
    except ValueError:
        return None
    return f"{year:04d}{month:02d}{day:02d}"

def extract_date_from_metadata(epub_path):
    """从 EPUB 元数据取期号日期。

    配方会把解析到的当期日期写进标题，例如
    "The New Yorker Magazine [Jul 08]"、"TIME Magazine [December 7th, 2026]"、
    "The Economist [2024-07-19]"；Calibre 也可能写入 Published 字段。
    """
    if not epub_path or not os.path.exists(epub_path):
        return None

    metadata, code = run_command(["ebook-meta", epub_path])
    if code != 0 or not metadata:
        return None

    # 1) 标题行最可靠：它来自配方解析出的当期日期
    for line in metadata.splitlines():
        if re.match(r"^\s*Title\b", line, re.IGNORECASE):
            date_str = extract_bracket_date(line) or extract_iso_date(line)
            if date_str:
                return date_str
    # 2) 字段名可能随界面语言变化，退化为全文找 "[Month DD, YYYY]"
    date_str = extract_bracket_date(metadata)
    if date_str:
        return date_str
    # 3) 最后看 Published 字段
    for line in metadata.splitlines():
        if re.match(r"^\s*Published\b", line, re.IGNORECASE):
            return extract_iso_date(line)
    return None

def normalize_issue_date(issue_date):
    """把用户输入（2024-05-04 / 2024/05/04 / 20240504）规范成 YYYYMMDD。

    URL 等无法解析成日期的输入返回 None。原实现直接 replace("-", "")，
    会把 "2024/07/08" 的斜杠带进目录名与资产名，导致后续写文件失败。
    """
    if not issue_date:
        return None
    digits = re.sub(r"\D", "", issue_date)
    if len(digits) != 8:
        return None
    try:
        datetime.strptime(digits, "%Y%m%d")
    except ValueError:
        return None
    return digits

def run_command(args):
    print(f"Running: {' '.join(args)}")
    # 创建环境变量副本，设置无头模式，避免 Qt 渲染报错
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    # 核心：禁用 QtWebEngine 的沙箱，允许以 root 权限在 Docker 里抓取
    env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
    
    # 改用 Popen 实现流式输出日志，防止长时间卡顿
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    full_output = []
    if process.stdout:
        for line in process.stdout:
            print(line, end="") # 实时流式输出
            full_output.append(line)
    process.wait()
    return "".join(full_output), process.returncode

def main():
    if len(sys.argv) < 2:
        print("Usage: python main.py <mag_id>")
        sys.exit(1)

    mag_id = sys.argv[1]
    if mag_id not in MAGZINES:
        print(f"Unknown magazine: {mag_id}")
        sys.exit(1)

    issue_date = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] and sys.argv[2] != "." else None

    # 特殊逻辑：自动将日期对齐到杂志的出版日
    if (mag_id == "te" or mag_id == "ny") and issue_date:
        try:
            # 兼容 YYYY-MM-DD, YYYYMMDD, YYYY/MM/DD
            clean_date = issue_date.replace("-", "").replace("/", "")
            dt_obj = datetime.strptime(clean_date, "%Y%m%d")
            
            # 对齐逻辑
            if mag_id == "te":
                # 经济学人：对齐到周六 (5)
                offset = (dt_obj.weekday() + 2) % 7
                target_fmt = "%Y-%m-%d"
                day_name = "Saturday"
            else:
                # 纽约客：对齐到周一 (0)
                offset = dt_obj.weekday()
                target_fmt = "%Y/%m/%d"
                day_name = "Monday"

            if offset > 0:
                dt_obj = dt_obj - timedelta(days=offset)
                old_date = issue_date
                issue_date = dt_obj.strftime(target_fmt)
                print(f"Adjusted date for {mag_id}: {old_date} -> {issue_date} ({day_name})")
            else:
                # 即使没偏移，也统一一下格式
                issue_date = dt_obj.strftime(target_fmt)
                
        except Exception as e:
            print(f"Warning: Failed to auto-adjust date: {e}")

    config = MAGZINES[mag_id]
    recipe = config["recipe"]
    
    if not os.path.exists(BOOKS_DIR):
        os.makedirs(BOOKS_DIR)

    # 0. 检查当前 IP (用于调试是否有代理生效)
    try:
        ip_info = subprocess.check_output(["curl", "-s", "https://ifconfig.me"], text=True).strip()
        print(f"Current Public IP: {ip_info}")
    except:
        pass

    # 1. 运行转换
    print(f"--- Fetching {config['name']} ---")
    raw_epub = "temp_output.epub"
    
    convert_args = ["ebook-convert", f"{recipe}.recipe", raw_epub]
    
    # ===== 关键修改：只对支持 date 参数的杂志传递 date =====
    if issue_date and mag_id in RECIPE_OPTIONS:
        opt_name = RECIPE_OPTIONS.get(mag_id)
        convert_args.append(f"--recipe-specific-option={opt_name}:{issue_date}")
        print(f"Using recipe option: {opt_name}:{issue_date}")
    elif issue_date and mag_id not in RECIPE_OPTIONS:
        print(f"Warning: {mag_id} does not support custom date parameter, ignoring it.")
    # ========================================================

    # 凭据：订阅制配方（如 The Economist）需要账号密码，由 action 以环境变量传入
    username = (os.environ.get("RECIPE_USERNAME") or "").strip()
    password = os.environ.get("RECIPE_PASSWORD") or ""
    if config.get("credentials") and not (username and password):
        print(f"Error: {config['name']} requires a subscription account.")
        print("       Configure the repository secrets RECIPE_USERNAME / RECIPE_PASSWORD,")
        print("       the workflow passes them to this script as environment variables.")
        sys.exit(1)
    if username:
        convert_args += ["--username", username, "--password", password]
        print(f"Using recipe credentials for {config['name']} (user: {username})")

    convert_output, code = run_command(convert_args)
    
    if code != 0 or not os.path.exists(raw_epub):
        print("Conversion failed.")
        sys.exit(1)

    # 2. 确定日期（优先级：转换日志 > 用户指定 > EPUB 元数据 > 当天）
    date_str = extract_date_from_output(convert_output, mag_id)

    if not date_str and issue_date:
        # 用户显式指定的日期最可靠，且能避免无年份标题（如 "[Jul 08]"）猜错年份
        date_str = normalize_issue_date(issue_date)
        if date_str:
            print(f"Extraction failed, using specified date: {date_str}")
        else:
            print(f"Warning: {issue_date!r} is not a usable issue date, ignoring it.")

    if not date_str:
        # 配方把期号日期写进 EPUB 的 Title / Published，临时文件名里没有日期
        date_str = extract_date_from_metadata(raw_epub)
        if date_str:
            print(f"Extraction failed, using metadata date: {date_str}")

    if not date_str:
        # 最后兜底使用当前日期
        date_str = datetime.now().strftime("%Y%m%d")
        print(f"Warning: Could not extract date, using current: {date_str}")

    # 期号日期必须是 8 位数字，否则会写坏目录名与 Release 资产名
    if not re.fullmatch(r"\d{8}", date_str):
        print(f"Warning: invalid issue date {date_str!r}, using current date")
        date_str = datetime.now().strftime("%Y%m%d")
    
    print(f"Publication Date: {date_str}")

    # 3. 重命名与目录组织
    # Release asset names avoid spaces because GitHub normalizes spaces to dots.
    safe_magazine_name = config["name"].replace(" ", "-")
    base_name = f"{date_str}-{safe_magazine_name}"
    target_dir = os.path.join(BOOKS_DIR, date_str)
    if not os.path.exists(target_dir):
        os.makedirs(target_dir)

    final_epub = os.path.join(target_dir, f"{base_name}.epub")
    final_pdf = os.path.join(target_dir, f"{base_name}.pdf")
    cover_jpg = os.path.join(target_dir, "cover.jpg")

    os.rename(raw_epub, final_epub)

    # 4. 提取封面
    run_command(["ebook-meta", final_epub, f"--get-cover={cover_jpg}"])

    # 5. 转换为 PDF
    print(f"Converting to PDF...")
    run_command(["ebook-convert", final_epub, final_pdf])

    # 6. 设置环境变量给 GitHub Actions
    if "GITHUB_ENV" in os.environ:
        with open(os.environ["GITHUB_ENV"], "a") as f:
            f.write(f"DATE={date_str}\n")
            f.write(f"MAG_FOLDER={config['folder']}\n")
            f.write(f"MAG_NAME={config['name']}\n")

    print(f"Success! Files saved in {target_dir}")

if __name__ == "__main__":
    main()

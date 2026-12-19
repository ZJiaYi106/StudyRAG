"""
文件工具函数
处理文件保存、格式校验
"""

from pathlib import Path
from fastapi import UploadFile

# 允许上传的文件类型
ALLOWED_EXTENSIONS = {
    ".pdf", ".md", ".markdown",   # 原有格式
    ".txt",                        # 纯文本
    ".docx",                       # Word 文档
    ".pptx",                       # PowerPoint 演示文稿
    ".xlsx", ".xls",              # Excel 表格（新旧格式）
}

# 最大文件大小 50MB
MAX_FILE_SIZE = 50 * 1024 * 1024


def validate_file(file: UploadFile) -> str:
    """
    校验上传文件的类型和大小。

    Args:
        file: FastAPI UploadFile 对象

    Returns:
        文件扩展名（小写，如 ".pdf"）

    Raises:
        ValueError: 文件类型不支持或文件过大
    """
    # 检查文件名
    if not file.filename:
        raise ValueError("文件名为空")

    # 检查扩展名
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"不支持的文件类型「{ext}」。"
            f"请上传以下格式：{', '.join(ALLOWED_EXTENSIONS)}"
        )

    if file.size is not None and file.size > MAX_FILE_SIZE:
        raise ValueError("文件不能超过 50MB")
    return ext


def save_upload_file(file: UploadFile, upload_dir: str, stored_name: str) -> str:
    """在工作线程中按块写入，名称由路由生成并登记。"""
    directory = Path(upload_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / stored_name
    size = 0
    with path.open("xb") as output:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_FILE_SIZE:
                raise ValueError("文件不能超过 50MB")
            output.write(chunk)
    return str(path)


def remove_file(file_path: str) -> None:
    # 失败时让调用方保留待清理状态，供重试。
    Path(file_path).unlink(missing_ok=True)

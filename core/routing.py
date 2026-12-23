def classify(text):
    business="待确认"

    if any(word in text for word in ("每天", "定时", "客户", "发布")):
        path = "正式项目"
    elif "临时" in text and ("网页" in text or "报告" in text):
        path = "临时协作"
    elif "复用" in text or "查看" in text:
        path = "例行业务"
    elif "开发" in text or "接口" in text:
        path = "正式项目"
    else:
        path = "待确认"

    return path, business

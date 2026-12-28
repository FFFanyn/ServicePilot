import re


def matches_credentials(user_texts: list[str], order_id: object, phone_last4: object) -> bool:
    if not isinstance(order_id, str) or not isinstance(phone_last4, str):
        return False
    if not re.fullmatch(r"(?:ORD|OL)\d{4,6}", order_id, re.IGNORECASE):
        return False
    if not re.fullmatch(r"[0-9]{4}", phone_last4):
        return False
    order_pattern = re.compile(
        r"(?<![A-Za-z0-9])" + re.escape(order_id) + r"(?![A-Za-z0-9])", re.IGNORECASE
    )
    orders = re.compile(r"(?<![A-Za-z0-9])(?:ORD|OL)\d{4,6}(?![A-Za-z0-9])", re.I)
    if len({oid.upper() for text in user_texts for oid in orders.findall(text)}) > 1:
        # 多订单只接受明确绑定的凭据，不能把两个订单的尾号互换。
        for text in reversed(user_texts):
            matches = list(orders.finditer(text))
            if len(matches) > 1 and re.search(r"\d{4}", text[: matches[0].start()]):
                # 尾号在订单前或混用两种书写顺序时无法稳定归属，要求逐笔确认。
                return False
            for i, match in enumerate(matches):
                if not order_pattern.fullmatch(match.group()):
                    continue
                end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
                segment = text if len(matches) == 1 else text[match.end() : end]
                phones = re.findall(
                    r"(?:手机(?:号)?|尾号|后四位|后4位)[^\d]{0,8}(\d{4})(?!\d)", segment
                )
                if phones or len(matches) > 1:
                    return phones == [phone_last4]
        return False
    has_order = any(order_pattern.search(text) for text in user_texts)
    phone_pattern = re.compile(
        r"(?:手机(?:号)?|尾号|后四位|后4位)[^\d]{0,8}" + re.escape(phone_last4) + r"(?!\d)"
    )
    bare_phone = re.compile(
        r"\s*(?:是|我的号码是)?\s*" + re.escape(phone_last4) + r"\s*[。.!！]?\s*"
    )
    has_phone = any(phone_pattern.search(text) or bare_phone.fullmatch(text) for text in user_texts)
    return bool(has_order and has_phone)

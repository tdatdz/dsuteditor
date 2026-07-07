"""Curated drama translation modes used by every Gemini subtitle workflow."""

from __future__ import annotations


TRANSLATION_MODES = [
    {
        "id": "ancient_time_travel",
        "label": "1. Cổ trang Xuyên không — 古装穿越剧",
        "description": "Lãng mạn cổ trang pha hài hiện đại; xuyên không, trọng sinh, hoàng cung, tu tiên nhẹ.",
        "style": "Cổ phong vừa phải, không nặng Hán Việt; giữ nét dí dỏm hiện đại khi thoại gốc có hài.",
        "address": "bệ hạ, hoàng thượng, thần, thiếp, nô tì, công tử, cô nương, điện hạ, vương gia, bổn cung, bản tiểu thư",
    },
    {
        "id": "xianxia_fantasy",
        "label": "2. Tiên hiệp Huyền huyễn — 仙侠玄幻剧",
        "description": "Thần tiên, tu chân, pháp thuật, tông môn, linh lực, ma đạo, yêu tộc và thần ma.",
        "style": "Trang trọng, thoát tục; dùng Hán Việt đúng chỗ nhưng vẫn dễ hiểu.",
        "address": "thượng thần, tôn thượng, bổn tọa, đệ tử, sư tôn, sư huynh, sư tỷ, đạo hữu, tiên quân, ma tôn",
    },
    {
        "id": "wuxia",
        "label": "3. Võ hiệp Cổ đại — 武侠古代剧",
        "description": "Giang hồ, kiếm hiệp, môn phái, ân oán, báo thù và huynh đệ kết nghĩa.",
        "style": "Mạnh mẽ, hào sảng, nghĩa khí; không mềm mại quá mức.",
        "address": "đại ca, huynh đệ, tại hạ, các hạ, tiền bối, thiếu hiệp, nữ hiệp, minh chủ, chưởng môn, bang chủ",
    },
    {
        "id": "palace_intrigue",
        "label": "4. Cung đấu Gia đấu — 宫斗宅斗剧",
        "description": "Đấu đá hoàng cung, hậu viện, đại gia tộc, đích nữ–thứ nữ và quyền lực nội trạch.",
        "style": "Ẩn ý, thâm sâu, rõ tôn ti; giữ nét đấu trí và mỉa mai kín đáo.",
        "address": "lão gia, phu nhân, nương nương, hoàng hậu, quý phi, tiểu thư, di nương, lão phu nhân, thiếp thân, nô tì",
    },
    {
        "id": "ceo_wealthy_family",
        "label": "5. Hào môn Thế gia / Tổng tài — 豪门世家 / 总裁剧",
        "description": "Tài phiệt, tổng tài, hôn nhân hợp đồng và tranh chấp gia tộc hiện đại.",
        "style": "Sang trọng, lạnh lùng, kiêu kỳ; tránh giọng quá teen trong bối cảnh nghiêm túc.",
        "address": "thiếu gia, tổng giám đốc, chủ tịch, thiếu phu nhân, phu nhân, trợ lý, thư ký",
    },
    {
        "id": "school_youth",
        "label": "6. Thanh xuân Vườn trường — 青春校园剧",
        "description": "Học đường, tình cảm trong sáng, bạn bè, lớp học và rung động đầu đời.",
        "style": "Trẻ trung, tự nhiên, gần gũi; không quá văn chương.",
        "address": "tớ–cậu, mình–cậu, anh–em, thầy–em, cô–em, bạn học, lớp trưởng",
    },
    {
        "id": "romantic_comedy",
        "label": "7. Hài hước Lãng mạn — 浪漫喜剧",
        "description": "Rom-com, thoại nhanh, tung hứng và tình huống dở khóc dở cười.",
        "style": "Dí dỏm, tự nhiên; Việt hóa nhẹ câu đùa nhưng không đổi ý.",
        "address": "anh–em, cậu–tớ, tôi–cô, tôi–anh, tên kia, đồ ngốc, đồ phiền phức",
    },
    {
        "id": "thriller_detective",
        "label": "8. Kinh dị Ly kỳ / Trinh thám — 悬疑恐怖剧",
        "description": "Phá án, giật gân, ma mị, bí ẩn, điều tra và tâm lý tội phạm.",
        "style": "Ngắn, lạnh, dồn dập; rõ nghĩa, căng thẳng và không hoa mỹ.",
        "address": "tôi–anh, tôi–cô, cảnh sát, đội trưởng, nghi phạm, nạn nhân, bác sĩ pháp y, thám tử",
    },
    {
        "id": "action_adventure",
        "label": "9. Hành động Phiêu lưu — 动作冒险剧",
        "description": "Đánh nhau, truy đuổi, sinh tồn, nhiệm vụ nguy hiểm và băng nhóm.",
        "style": "Dứt khoát, mạnh, thô ráp vừa phải; câu ngắn, có lực.",
        "address": "tôi–cậu, tôi–anh, đội trưởng, đại ca, sếp, anh em, thằng đó, bọn chúng",
    },
    {
        "id": "scifi_apocalypse",
        "label": "10. Khoa học Viễn tưởng / Mạt thế — 科幻末世剧",
        "description": "Tương lai, AI, robot, tận thế, zombie, thảm họa và công nghệ cao.",
        "style": "Lạnh, lý tính, hiện đại; thuật ngữ công nghệ chính xác và nhất quán.",
        "address": "chỉ huy, tiến sĩ, hệ thống, người sống sót, đơn vị, AI, tổ đội, căn cứ",
    },
    {
        "id": "war_republican_era",
        "label": "11. Chiến tranh Lịch sử / Dân quốc — 民国历史剧",
        "description": "Thời chiến, Dân quốc, quân đội, chính trị và tình yêu trong loạn lạc.",
        "style": "Nghiêm túc, có màu lịch sử và khí chất thời đại nhưng vẫn dễ hiểu.",
        "address": "tư lệnh, thiếu gia, phu nhân, tiểu thư, tiên sinh, cô nương, trưởng quan, huynh, muội",
    },
    {
        "id": "modern_urban",
        "label": "12. Hiện đại Đô thị — 都市剧",
        "description": "Công sở, gia đình, tình yêu thực tế, áp lực xã hội và đời sống thường ngày.",
        "style": "Chân thực như người Việt nói; không cổ phong, không lố ngôn tình.",
        "address": "anh–em, tôi–cô, tôi–anh, sếp, đồng nghiệp, bố, mẹ, con, bạn bè",
    },
    {
        "id": "neutral_logic",
        "label": "13. Dịch bình thường nhưng logic và hay",
        "description": "Ưu tiên chính xác logic, ngữ nghĩa, quan hệ nhân vật và cấu trúc câu gốc.",
        "style": "Mượt nhưng không hoa mỹ; không tự sáng tác, phóng tác hoặc đổi nghĩa.",
        "address": "Tự suy luận; khi chưa chắc dùng trung tính như tôi–anh/cô hoặc tôi–cậu",
    },
    {
        "id": "auto_genre",
        "label": "14. AI tự động phân tích & chọn thể loại",
        "description": "AI đọc bối cảnh mẫu thoại rồi chọn đúng một thể loại từ mode 1 đến mode 12.",
        "style": "Phân tích sâu quan hệ, thời đại và sắc thái trước khi dịch; không tự chọn mode 13.",
        "address": "Tuân theo mode 1–12 đã chọn và giữ nhất quán trong toàn bộ SRT",
    },
]

_BY_LABEL = {mode["label"]: mode for mode in TRANSLATION_MODES}
_BY_ID = {mode["id"]: mode for mode in TRANSLATION_MODES}


def translation_mode_prompt(value: str) -> str:
    mode = _BY_LABEL.get(value) or _BY_ID.get(value) or TRANSLATION_MODES[12]
    prompt = (
        f"Chế độ dịch: {mode['label']}\n"
        f"Bối cảnh: {mode['description']}\n"
        f"Phong cách: {mode['style']}\n"
        f"Xưng hô gợi ý: {mode['address']}.\n"
        "Phải suy luận giới tính, vai vế, quan hệ và duy trì cách xưng hô "
        "nhất quán qua các đoạn."
    )
    if mode["id"] == "auto_genre":
        choices = "\n".join(
            f"- {item['label']}: {item['description']}"
            for item in TRANSLATION_MODES[:12]
        )
        prompt += (
            "\nTrước khi dịch, hãy âm thầm chọn chính xác một mode trong "
            "danh sách 1–12 dưới đây; tuyệt đối không chọn mode 13:\n"
            + choices
        )
    return prompt


def translation_mode_description(value: str) -> str:
    mode = _BY_LABEL.get(value) or _BY_ID.get(value)
    return mode["description"] if mode else ""

from baymax.agent.adapters import get_adapter

MSGS = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]


def test_gemma_render_matches_official_template():
    # google/gemma-4-E4B-it chat_template.jinja(2026-07-09)를 같은 메시지로 렌더링한 결과
    g = get_adapter("gemma")
    assert g.render(MSGS, add_bos=True) == "<bos><|turn>system\nSYS<turn|>\n<|turn>user\nUSER<turn|>\n<|turn>model\n"
    assert g.render(MSGS, add_bos=True, thinking=True) == (
        "<bos><|turn>system\n<|think|>\nSYS<turn|>\n<|turn>user\nUSER<turn|>\n<|turn>model\n")


def test_gemma_render_without_bos_for_backends_that_add_it():
    assert not get_adapter("gemma").render(MSGS, add_bos=False).startswith("<bos>")


def test_gemma_clean_output_drops_thought_block_and_control_tokens():
    g = get_adapter("gemma")
    assert g.clean_output('<|channel>thought\n생각<channel|>{"a": 1}<turn|>') == '{"a": 1}'
    assert g.clean_output('{"a": 1}') == '{"a": 1}'


# 아래 기대 문자열은 각 모델의 공식 chat template을 jinja2로 같은 메시지에 렌더링한 결과다 (2026-11-23).
# 실제 코칭 입력 100건에서도 공식 템플릿과 같은 문자열이 나오는 것을 확인했다.

def test_qwen_render_matches_official_template():
    q = get_adapter("qwen")  # Qwen/Qwen3.5-4B chat_template.jinja
    assert q.render(MSGS, add_bos=True) == (
        "<|im_start|>system\nSYS<|im_end|>\n<|im_start|>user\nUSER<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
    assert q.render(MSGS, add_bos=True, thinking=True).endswith("<|im_start|>assistant\n<think>\n")
    assert q.render([{"role": "user", "content": " USER\n"}], add_bos=False) == (
        "<|im_start|>user\nUSER<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")  # 공식 템플릿은 내용을 trim한다
    assert q.clean_output('생각</think>\n\n{"a": 1}<|im_end|>') == '{"a": 1}'


def test_exaone_render_matches_official_template():
    e = get_adapter("exaone")  # LGAI-EXAONE/EXAONE-4.0-1.2B-GGUF chat_template.jinja
    assert e.render(MSGS, add_bos=True) == (
        "[|system|]\nSYS[|endofturn|]\n[|user|]\nUSER[|endofturn|]\n[|assistant|]\n<think>\n\n</think>\n\n")
    assert e.render(MSGS, add_bos=True, thinking=True).endswith("[|assistant|]\n<think>\n")
    assert e.clean_output('{"a": 1}[|endofturn|]') == '{"a": 1}'


def test_kanana_render_matches_official_template():
    k = get_adapter("kanana")  # kakaocorp/kanana-1.5-2.1b-instruct-2505 tokenizer_config.json chat_template
    assert k.render(MSGS, add_bos=True) == (
        "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n\n<|eot_id|>"
        "<|start_header_id|>system<|end_header_id|>\n\nSYS<|eot_id|>"
        "<|start_header_id|>user<|end_header_id|>\n\nUSER<|eot_id|>"
        "<|start_header_id|>assistant<|end_header_id|>\n\n")
    assert not k.render(MSGS, add_bos=False).startswith("<|begin_of_text|>")
    assert k.clean_output('{"a": 1}<|eot_id|>') == '{"a": 1}'


def test_hyperclovax_render_matches_gguf_template():
    h = get_adapter("hyperclovax")  # naver-ellm GGUF의 tokenizer.chat_template
    assert h.render(MSGS, add_bos=True) == (
        "<|im_start|>system\nSYS<|im_end|>\n<|im_start|>user\nUSER<|im_end|>\n<|im_start|>assistant\n")
    assert h.clean_output('{"a": 1}<|im_end|><|endofturn|>') == '{"a": 1}'

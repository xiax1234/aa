"""Tests for clarification continuation in instance mode.

验证"菜单确认续接"场景：
- 第1轮 aPaaS agent 返回 clarification_required，要求用户确认菜单
- 第2轮用户直接回复菜单名，系统应识别为确认回复而非新查询
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from marsagent.core.orchestrator_shortcuts import _detect_pending_clarification


@pytest.fixture
def mock_messages_with_clarification():
    """模拟包含 clarification_required 的消息历史。"""
    return [
        {
            "role": "user",
            "content": "帮我查一下项目收入管理中aPaaS业务线的2月份预计开票的有哪些?",
        },
        {
            "role": "assistant",
            "content": (
                "为避免查错菜单，我需要先确认本次查询要用哪个菜单（你当前需求关键词：项目收入管理）。\n"
                "请回复以下菜单名之一：\n"
                "1. 项目收入管理\n"
                "确认后我会按该菜单执行查询。"
            ),
            "metadata": {
                "agent_results": {
                    "step0": {
                        "agent_name": "apaas_agent",
                        "success": True,
                        "data": {
                            "clarification_required": True,
                            "requested_keywords": ["项目收入管理"],
                        },
                    }
                }
            },
        },
        {
            "role": "user",
            "content": "项目收入管理",
        },
    ]


@pytest.fixture
def mock_messages_normal():
    """模拟正常对话（无 clarification）。"""
    return [
        {
            "role": "user",
            "content": "帮我查一下商机管理",
        },
        {
            "role": "assistant",
            "content": "以下是商机管理的查询结果...",
            "metadata": {
                "agent_results": {
                    "step0": {
                        "agent_name": "apaas_agent",
                        "success": True,
                        "data": {"row_count": 10},
                    }
                }
            },
        },
    ]


@pytest.fixture
def mock_messages_content_only_clarification():
    """模拟 metadata 中没有 clarification_required 但 content 包含确认文案的情况。"""
    return [
        {
            "role": "user",
            "content": "帮我查下工单",
        },
        {
            "role": "assistant",
            "content": (
                "为避免查错菜单，我需要先确认本次查询要用哪个菜单（你当前需求关键词：工单）。\n"
                "请回复以下菜单名之一：\n"
                "1. 问题工单\n"
                "2. 支持工单\n"
                "确认后我会按该菜单执行查询。"
            ),
            "metadata": {},
        },
    ]


@pytest.mark.asyncio
async def test_detect_clarification_with_metadata(mock_messages_with_clarification):
    """测试通过 metadata.agent_results.data.clarification_required 检测。"""
    with patch("marsagent.core.orchestrator_shortcuts.memory_manager") as mock_mm:
        mock_mm.get_messages = AsyncMock(return_value=mock_messages_with_clarification)
        result = await _detect_pending_clarification("sess_test")

    assert result is not None
    assert result["original_query"] == "帮我查一下项目收入管理中aPaaS业务线的2月份预计开票的有哪些?"


@pytest.mark.asyncio
async def test_detect_clarification_content_fallback(mock_messages_content_only_clarification):
    """测试通过 assistant 消息内容中的"请回复以下菜单名之一"检测。"""
    with patch("marsagent.core.orchestrator_shortcuts.memory_manager") as mock_mm:
        mock_mm.get_messages = AsyncMock(return_value=mock_messages_content_only_clarification)
        result = await _detect_pending_clarification("sess_test")

    assert result is not None
    assert result["original_query"] == "帮我查下工单"


@pytest.mark.asyncio
async def test_no_clarification_detected(mock_messages_normal):
    """正常对话不应被误判为 clarification。"""
    with patch("marsagent.core.orchestrator_shortcuts.memory_manager") as mock_mm:
        mock_mm.get_messages = AsyncMock(return_value=mock_messages_normal)
        result = await _detect_pending_clarification("sess_test")

    assert result is None


@pytest.mark.asyncio
async def test_empty_session():
    """空 session 不应触发 clarification 检测。"""
    with patch("marsagent.core.orchestrator_shortcuts.memory_manager") as mock_mm:
        mock_mm.get_messages = AsyncMock(return_value=[])
        result = await _detect_pending_clarification("sess_test")

    assert result is None


@pytest.mark.asyncio
async def test_no_session_id():
    """无 session_id 应直接返回 None。"""
    result = await _detect_pending_clarification("")
    assert result is None


@pytest.mark.asyncio
async def test_memory_error_graceful():
    """内存获取异常时应优雅降级。"""
    with patch("marsagent.core.orchestrator_shortcuts.memory_manager") as mock_mm:
        mock_mm.get_messages = AsyncMock(side_effect=Exception("DB error"))
        result = await _detect_pending_clarification("sess_test")

    assert result is None

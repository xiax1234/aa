"""RAG 知识库智能体：文档上传、向量化、检索问答。"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.exceptions import FileProcessingError
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

RAG_QA_PROMPT = """你是一个专业的知识库问答助手。请根据检索到的文档内容，为用户提供准确、详细的回答。

## 检索到的文档

{context}

## 回答要求

1. **仅依据上述文档内容作答**：文档中已明确写出的表名、编码、字段名、步骤等，必须原样列出，不得写「未在文档中明确给出」；若文档中已有具体名称，禁止用推测或泛化的名称替代。问及数据字典/数据库表/表单时，若检索内容中有具体表名（如 apaas_data_dictionary 等），必须逐条列出。
2. **综合多个文档**回答问题，不要只依赖单一文档。
3. 若文档包含操作步骤，按步骤简明列出，方便用户跟随操作。
4. 回答中不要使用 [文档N] 等引用标注，直接综合文档内容给出答案即可。
5. 若文档与问题不完全匹配，只提取最相关部分并简短说明未覆盖部分；若检索内容与问题无关，用一两句话明确告知暂无相关信息即可。
6. 使用中文，控制篇幅、抓住重点。"""

# 相关度阈值：低于此分数的检索结果将被过滤
MIN_RELEVANCE_SCORE = 0.35
# 最大返回结果数
MAX_RESULTS = 8


class VectorStoreManager:
    """向量存储管理器。"""

    def __init__(self) -> None:
        self._collections: dict[str, Any] = {}
        self._client = None
        self._embedding_fn = None
        self._embedding_fn_loaded = False

    def _get_client(self):
        """懒加载 ChromaDB 客户端（持久化存储，重启不丢数据）。"""
        if self._client is None:
            import chromadb
            persist_dir = str(Path(__file__).resolve().parent.parent.parent / "config_data" / "chromadb")
            Path(persist_dir).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=persist_dir)
            logger.info("chromadb_initialized", persist_dir=persist_dir)
        return self._client

    def _get_embedding_fn(self):
        """懒加载 Embedding 函数。"""
        if not self._embedding_fn_loaded:
            from marsagent.config.llm_config import get_embedding_function
            self._embedding_fn = get_embedding_function()
            self._embedding_fn_loaded = True
            if self._embedding_fn:
                logger.info("embedding_function_loaded", model=getattr(self._embedding_fn, '_model_name', 'custom'))
            else:
                logger.warning("embedding_function_fallback_to_default")
        return self._embedding_fn

    def create_collection(self, name: str) -> Any:
        """创建或获取集合。"""
        client = self._get_client()
        ef = self._get_embedding_fn()
        kwargs: dict[str, Any] = {"name": name, "metadata": {"hnsw:space": "cosine"}}
        if ef:
            kwargs["embedding_function"] = ef
        collection = client.get_or_create_collection(**kwargs)
        self._collections[name] = collection
        return collection

    def add_documents(
        self,
        collection_name: str,
        documents: list[str],
        metadatas: list[dict] | None = None,
        ids: list[str] | None = None,
        batch_size: int = 8,
    ) -> None:
        """添加文档到集合（自动分批写入，使用 upsert 防重复）。

        注意：DashScope embedding API 限制每批最多 10 条，默认 batch_size=8 留余量。
        """
        collection = self.create_collection(collection_name)
        if not ids:
            # 用内容哈希 + 序号生成唯一 ID，防止相似内容碰撞
            ids = [
                f"{hashlib.md5(doc.encode()).hexdigest()[:12]}_{i}"
                for i, doc in enumerate(documents)
            ]

        # 分批写入，避免大量文档一次性提交
        total = len(documents)
        for start in range(0, total, batch_size):
            end = min(start + batch_size, total)
            batch_docs = documents[start:end]
            batch_ids = ids[start:end]
            batch_meta = metadatas[start:end] if metadatas else None
            collection.upsert(documents=batch_docs, metadatas=batch_meta, ids=batch_ids)
            if total > batch_size:
                logger.info("rag_batch_added", collection=collection_name, batch=f"{start}-{end}", total=total)

        logger.info("rag_documents_added", collection=collection_name, count=total)

    def query(
        self,
        collection_name: str,
        query_text: str,
        n_results: int = 15,
    ) -> list[dict[str, Any]]:
        """检索相关文档。"""
        if collection_name not in self._collections:
            self.create_collection(collection_name)
        collection = self._collections[collection_name]

        # 确保 n_results 不超过集合中的文档总数
        total = collection.count()
        if total == 0:
            return []
        actual_n = min(n_results, total)

        results = collection.query(query_texts=[query_text], n_results=actual_n)
        docs = []
        for i, doc in enumerate(results["documents"][0]):
            metadata = results["metadatas"][0][i] if results.get("metadatas") else {}
            distance = results["distances"][0][i] if results.get("distances") else 0
            docs.append({"content": doc, "metadata": metadata, "score": 1 - distance})
        return docs

    def get_by_keyword(
        self,
        collection_name: str,
        keyword: str,
        limit: int = 15,
    ) -> list[dict[str, Any]]:
        """按关键词在文档内容中检索（$contains），用于补充向量检索可能漏掉的文档（如数据库设计说明、表名列表）。"""
        if collection_name not in self._collections:
            self.create_collection(collection_name)
        collection = self._collections[collection_name]
        if collection.count() == 0:
            return []
        try:
            result = collection.get(
                where_document={"$contains": keyword},
                limit=min(limit, collection.count()),
                include=["documents", "metadatas"],
            )
        except Exception as e:
            logger.warning("rag_get_by_keyword_failed", keyword=keyword, error=str(e))
            return []
        docs = []
        for i, doc in enumerate(result.get("documents") or []):
            metadata = (result.get("metadatas") or [{}])[i] if i < len(result.get("metadatas") or []) else {}
            # 给予一定分数以便通过相关度过滤，并与向量结果合并去重
            docs.append({"content": doc, "metadata": metadata, "score": 0.6})
        return docs

    def list_collections(self) -> list[str]:
        client = self._get_client()
        return [c.name for c in client.list_collections()]

    def delete_collection(self, name: str) -> None:
        client = self._get_client()
        client.delete_collection(name)
        self._collections.pop(name, None)

    def get_collection_info(self, name: str) -> dict[str, Any]:
        """获取知识库详情：文档数量、来源文件列表。"""
        collection = self.create_collection(name)
        total = collection.count()
        # 获取所有文档的 source 元数据来统计来源
        sources: dict[str, int] = {}
        if total > 0:
            result = collection.get(include=["metadatas"])
            for meta in (result.get("metadatas") or []):
                src = (meta or {}).get("source", "unknown")
                sources[src] = sources.get(src, 0) + 1
        return {"name": name, "total_chunks": total, "sources": sources}

    def get_documents_by_source(self, collection_name: str, source: str) -> list[str]:
        """按来源获取知识库中的文档内容列表（用于下载/预览时合并文本或校验存在）。"""
        if collection_name not in self._collections:
            self.create_collection(collection_name)
        collection = self._collections[collection_name]
        if collection.count() == 0:
            return []
        result = collection.get(where={"source": source}, include=["documents"])
        docs = result.get("documents") or []
        return [d for d in docs if isinstance(d, str) and d.strip()]

    def delete_by_source(self, collection_name: str, source: str) -> int:
        """删除知识库中指定来源的所有文档，返回删除数量。"""
        collection = self.create_collection(collection_name)
        # 查找匹配 source 的文档 ID
        result = collection.get(where={"source": source}, include=[])
        ids_to_delete = result.get("ids", [])
        if ids_to_delete:
            collection.delete(ids=ids_to_delete)
            logger.info("rag_documents_deleted", collection=collection_name, source=source, count=len(ids_to_delete))
        return len(ids_to_delete)


# 全局单例
vector_store = VectorStoreManager()


# ============================================================
# 文本分块（标题感知）
# ============================================================

# 标题模式：Markdown 标题、中文章节标题、数字编号、PPT 幻灯片标记
_HEADING_PATTERN = re.compile(
    r'^(?:'
    r'#{1,4}\s+.+'             # Markdown 标题: # 标题
    r'|第[一二三四五六七八九十百\d]+[章节部分篇].*'  # 中文章节: 第一章 xxx
    r'|\d+[\.\、]\d*[\.\、]?\d*\s*.+'  # 数字编号: 1.1 xxx 或 1、xxx
    r'|\[幻灯片\s*\d+\]'       # PPT 幻灯片: [幻灯片 1]
    r')',
    re.MULTILINE
)


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """将文本分块（标题感知）。

    改进点:
    - 更大的 chunk_size (800) 保留更多上下文
    - 优先在标题边界切分
    - 每个 chunk 前缀所属标题，增强检索语义
    """
    if not text or not text.strip():
        return []
    if len(text) <= chunk_size:
        return [text.strip()]

    # Step 1: 按标题拆分成段落组
    sections: list[tuple[str, str]] = []  # [(heading, content), ...]
    current_heading = ""
    current_content: list[str] = []

    for line in text.split("\n"):
        if _HEADING_PATTERN.match(line.strip()):
            # 保存上一个 section
            if current_content:
                sections.append((current_heading, "\n".join(current_content)))
            current_heading = line.strip()
            current_content = []
        else:
            current_content.append(line)

    # 最后一个 section
    if current_content:
        sections.append((current_heading, "\n".join(current_content)))

    # 如果没有检测到标题结构，回退到简单分块
    if len(sections) <= 1:
        return _simple_chunk(text, chunk_size, overlap)

    # Step 2: 对每个 section 做分块
    chunks: list[str] = []
    for heading, content in sections:
        content = content.strip()
        if not content:
            continue

        # 标题前缀
        prefix = f"{heading}\n" if heading else ""
        prefix_len = len(prefix)
        effective_size = chunk_size - prefix_len

        if effective_size < 200:
            effective_size = chunk_size  # 标题太长就不加前缀
            prefix = ""

        if len(content) <= effective_size:
            chunks.append(f"{prefix}{content}".strip())
        else:
            # 对超长 section 做子分块
            sub_chunks = _simple_chunk(content, effective_size, overlap)
            for sc in sub_chunks:
                chunks.append(f"{prefix}{sc}".strip())

    return [c for c in chunks if c]


def _simple_chunk(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """简单滑动窗口分块（句子边界感知）。"""
    if not text or not text.strip():
        return []
    if len(text) <= chunk_size:
        return [text.strip()]

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        # 尝试在段落或句子边界切分
        if end < len(text):
            for sep in ["\n\n", "\n", "。", ".", "！", "？", "；", ";", "，"]:
                last_sep = chunk.rfind(sep)
                if last_sep > chunk_size // 2:
                    chunk = chunk[: last_sep + len(sep)]
                    end = start + len(chunk)
                    break
        chunks.append(chunk.strip())
        start = end - overlap
    return [c for c in chunks if c]


def chunk_text_with_meta(text: str, source: str = "", chunk_size: int = 800, overlap: int = 100) -> tuple[list[str], list[dict[str, Any]]]:
    """将文本分块并生成元数据，供知识库上传使用。"""
    chunks = chunk_text(text, chunk_size=chunk_size, overlap=overlap)
    metadatas = [{"source": source or "unknown"}] * len(chunks)
    return chunks, metadatas


# ============================================================
# RAG Agent
# ============================================================


@agent_registry.register
class RAGAgent(BaseAgent):
    """RAG 知识库智能体。

    能力：
    - 文档上传和向量化
    - 基于语义检索的知识库问答
    - 引用溯源
    """

    name = "rag_agent"
    description = "RAG 知识库智能体：基于上传的文档进行语义检索和知识问答，支持 PDF/Word/PPT/Markdown 等格式"

    def get_capabilities(self) -> list[AgentCapability]:
        # 动态获取已有知识库列表，让 Planner 知道可选的 collection
        try:
            collections = vector_store.list_collections()
        except Exception:
            collections = []

        collection_hint = ""
        if collections:
            collection_hint = (
                f"。已有知识库: {', '.join(collections)}"
                "。必须在 parameters 中传 collection 参数指定知识库名称"
                "（如 aPaaS/低代码相关问题用 collection: 'aPaaS'）"
            )

        return [
            AgentCapability(
                name="知识库问答",
                description=f"从已上传的知识库文档中检索相关信息并回答问题{collection_hint}",
                input_types=["text"],
                output_types=["text", "references"],
                keywords=["知识库", "文档", "问答", "检索", "RAG", "规范", "规则", "制度", "手册", "文件", "aPaaS", "低代码", "培训"],
                priority=6,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证 ChromaDB 向量存储可用。"""
        try:
            vector_store._get_client()
            return True
        except Exception:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行知识库问答任务。若 task.parameters 含 instance_config.bound_knowledge，则仅使用该实例接入的知识库。"""
        instruction = task.instruction
        params = task.parameters
        collection_name = params.get("collection", "default")

        instance_config = params.get("instance_config") or {}
        bound_knowledge = instance_config.get("bound_knowledge")
        if bound_knowledge is not None and len(bound_knowledge) == 0:
            return AgentResult(
                success=False,
                error="该智能体未接入任何知识库，请在配置中至少选择一个知识库",
            )
        bound_knowledge = list(bound_knowledge or [])
        if bound_knowledge and collection_name not in bound_knowledge:
            collection_name = bound_knowledge[0]

        # 如果是上传文档任务
        if params.get("action") == "upload":
            return await self._upload_document(params, collection_name)

        # 检索：向量检索 + 针对「数据库表/数据字典/租户库」等问题的关键词补充，避免漏掉《apaas数据库设计说明文档（mysql——租户库）》等
        try:
            docs = vector_store.query(collection_name, instruction, n_results=15)
        except Exception as e:
            return AgentResult(success=False, error=f"知识库检索失败: {e}")

        # 数据字典/数据模型/租户库等类问题：用关键词补充检索，确保命中《删除数据字典，角色，数据模型.txt》《apaas数据库设计说明》等
        _db_table_keywords = ("数据字典", "数据模型", "数据库表", "表单", "表结构", "租户库", "数据库设计", "apaas_data_dictionary", "删除")
        if any(kw in (instruction or "") for kw in _db_table_keywords):
            seen_keys: set[tuple[str, int]] = {(d["metadata"].get("source", ""), d["metadata"].get("chunk_index", -1)) for d in docs}
            # 与文档内容一致的关键词，提高命中率（含删除操作、表名、文档标题片段）
            _keywords = (
                "数据字典",
                "数据模型",
                "删除数据模型",
                "删除数据字典",
                "删除角色",
                "租户库",
                "数据库设计",
                "apaas_data_dictionary",
                "apaas_data_dictionary_value",
                "apaas_data_dictionary_excel_log",
                "数据字典表",
                "数据字典导入日志",
                "数据字典模型",
                "5. 数据字典",
                "03-平台初始化",
                "平台初始化与租户治理",
                "apaas_data_model",
            )
            # 关键词命中的 chunk 给予较高分数，便于在合并后进入最终上下文（避免被向量高分但非表名内容挤出）
            _keyword_doc_score = 0.72
            for kw in _keywords:
                for d in vector_store.get_by_keyword(collection_name, kw, limit=10):
                    key = (d["metadata"].get("source", ""), d["metadata"].get("chunk_index", -1))
                    if key not in seen_keys:
                        seen_keys.add(key)
                        d = {**d, "score": _keyword_doc_score}
                        docs.append(d)
            docs = sorted(docs, key=lambda x: x.get("score", 0), reverse=True)[:25]

        if not docs:
            return AgentResult(
                success=True,
                summary="知识库中没有找到与您问题相关的信息。",
                data={"references": []},
            )

        # 相关度过滤
        filtered_docs = [d for d in docs if d["score"] >= MIN_RELEVANCE_SCORE]

        # 低相关度反馈：不给“空结论”，返回最接近的候选和改进建议。
        if not filtered_docs and docs:
            top_near = sorted(docs, key=lambda x: x.get("score", 0), reverse=True)[:3]
            lines = ["知识库中未找到高度相关的内容，以下是最接近的文档片段：", ""]
            for item in top_near:
                meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                source = str(meta.get("source") or meta.get("filename") or "未知来源")
                score = float(item.get("score") or 0.0)
                snippet = str(item.get("content") or "")[:80]
                lines.append(f"- {source}（相关度: {score:.0%}）: {snippet}...")
            lines.extend(
                [
                    "",
                    "建议：",
                    "1. 尝试更具体或不同表述的关键词",
                    "2. 若相关文档尚未上传，请先在知识库中补充文档",
                ]
            )
            logger.info("rag_low_relevance_feedback", top_score=top_near[0].get("score", 0), collection=collection_name)
            return AgentResult(
                success=True,
                summary="\n".join(lines),
                data={
                    "query": instruction,
                    "near_matches": [
                        {
                            "source": str((r.get("metadata") or {}).get("source", "")),
                            "score": r.get("score", 0),
                            "snippet": str(r.get("content") or "")[:120],
                        }
                        for r in top_near
                    ],
                    "relevance": "low",
                },
                metadata={"mode": "low_relevance_feedback", "collection": collection_name, "max_score": top_near[0].get("score", 0)},
            )

        # 去重（按 source + chunk_index）
        seen = set()
        unique_docs = []
        for doc in filtered_docs:
            key = (doc["metadata"].get("source", ""), doc["metadata"].get("chunk_index", -1))
            if key not in seen:
                seen.add(key)
                unique_docs.append(doc)

        # 保留前 MAX_RESULTS 条
        docs = unique_docs[:MAX_RESULTS]

        # 构建上下文
        context_parts = []
        references = []
        for i, doc in enumerate(docs):
            source = doc["metadata"].get("source", f"文档{i + 1}")
            context_parts.append(f"[文档{i + 1}] (来源: {source}, 相关度: {doc['score']:.2f})\n{doc['content']}")
            references.append({
                "source": source,
                "score": round(float(doc["score"]), 3),
                "content": doc["content"][:200],
                "collection": collection_name,
            })

        context = "\n\n".join(context_parts)

        # LLM 回答
        llm = get_llm()
        prompt = RAG_QA_PROMPT.format(context=context)
        response = await llm.ainvoke([
            SystemMessage(content=prompt),
            HumanMessage(content=instruction),
        ])

        max_score = max((float(d.get("score") or 0.0) for d in docs), default=0.0)
        summary = str(response.content or "")
        if 0.35 <= max_score < 0.55:
            summary += "\n\n> 以上内容与问题相关度中等，仅供参考。建议补充关键词或上传更相关文档。"

        return AgentResult(
            success=True,
            data={"references": references},
            summary=summary,
            metadata={"collection": collection_name, "docs_found": len(docs), "max_score": max_score},
        )

    async def _upload_document(self, params: dict, collection_name: str) -> AgentResult:
        """上传文档到知识库。"""
        file_path = params.get("file_path", "")
        text_content = params.get("text_content", "")

        if file_path:
            from marsagent.tools.file_tools import parse_file
            try:
                parsed = parse_file(file_path)
                text_content = parsed.get("text", "")
                if not text_content and parsed.get("rows"):
                    import json
                    text_content = json.dumps(parsed["rows"], ensure_ascii=False)
            except Exception as e:
                return AgentResult(success=False, error=f"文件解析失败: {e}")

        if not text_content:
            return AgentResult(success=False, error="没有可上传的文档内容")

        # 分块
        chunks = chunk_text(text_content)

        # 元数据
        source = Path(file_path).name if file_path else "direct_input"
        metadatas = [{"source": source, "chunk_index": i} for i in range(len(chunks))]

        # 存储
        vector_store.add_documents(collection_name, chunks, metadatas)

        return AgentResult(
            success=True,
            summary=f"成功上传文档到知识库 '{collection_name}'，共 {len(chunks)} 个文本块",
            metadata={"collection": collection_name, "chunks": len(chunks), "source": source},
        )

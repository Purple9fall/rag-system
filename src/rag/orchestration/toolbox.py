"""Knowledge tools backed by this project's retrieval funnel and document store."""
from __future__ import annotations

import json

from rag.models import SearchFilters
from .retriever import candidate_scope


class KnowledgeToolBox:
    def __init__(self, funnel):
        self.funnel = funnel
        self.sources = {}
        self._refs = {}

    def restore_sources(self, messages):
        """Rehydrate citation IDs from checkpointed tool results for the current thread."""
        self.sources.clear()
        self._refs.clear()
        for msg in messages:
            artifact = getattr(msg, 'artifact', None)
            if isinstance(artifact, dict):
                self.sources.update(artifact.get('sources', {}))
        self._refs.update({source['chunk_id']: ref for ref, source in self.sources.items()})

    def _remember(self, source):
        ref = self._refs.get(source['chunk_id'])
        if ref is None:
            ref = f'S{len(self.sources) + 1}'
            self._refs[source['chunk_id']] = ref
        self.sources[ref] = source
        return ref

    def run(self, name, args):
        if name == 'search_documents':
            filters = SearchFilters(tags=args.get('tags'), tags_match_all=True)
            k = min(20, max(1, int(args.get('top_k') or 5)))
            result = self.funnel.search(args['query'], filters=filters, final_top_k=k)
            lines = []
            for candidate in result.candidates:
                scope = candidate_scope(candidate)
                source = {key: getattr(candidate, key) for key in ('file_name', 'chunk_index', 'chunk_id', 'doc_id')}
                ref = self._remember({**source, 'content_scope': scope})
                label = ' [CHỈ ABSTRACT]' if scope == 'abstract_only' else f' [{scope}]'
                lines.append(f'[{ref}] {candidate.file_name} (chunk {candidate.chunk_index}){label}\n{candidate.text}')
            return '\n\n'.join(lines) or 'Không tìm thấy tài liệu.'
        if name == 'list_documents':
            rows = self.funnel.metadata.list_documents(tag=args.get('tag'), file_type=args.get('file_type'))
            return json.dumps(rows, default=str, ensure_ascii=False)
        if name == 'read_context':
            ref = str(args['ref']).strip('[]')
            source = self.sources.get(ref)
            if not source:
                return 'Nguồn chưa được truy xuất trong phiên này.'
            window = min(3, max(0, int(args.get('window', 1))))
            rows = self.funnel.metadata.get_context(source['doc_id'], source['chunk_index'], window)
            lines = []
            for row in rows:
                context_ref = self._remember({**source, 'chunk_id': str(row['id']), 'chunk_index': row['chunk_index']})
                lines.append(f'[{context_ref}] {source["file_name"]} chunk {row["chunk_index"]} [{source["content_scope"]}]\n{row["text"]}')
            return '\n\n'.join(lines) or 'Không tìm thấy đoạn lân cận.' 
        raise ValueError(f'Unknown knowledge tool: {name}')

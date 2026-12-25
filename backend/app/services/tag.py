from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, ConflictError, NotFoundError, UnprocessableError
from app.models.tag import Tag
from app.repositories.tag import TagRepository
from app.schemas.tag import MAX_TAGS_PER_USER, TagMerge, TagOut, TagRename, tag_key
from app.services.audit import AuditEvent, AuditService


class TagService:
    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.user_id = user_id
        self.tags = TagRepository(session, user_id)
        self.audit = AuditService(session)

    def list_all(self) -> list[TagOut]:
        return [TagOut(id=tag.id, name=tag.name, usage_count=count) for tag, count in self.tags.list_with_counts()]

    def names_for(self, transaction_ids: list[int]) -> dict[int, list[str]]:
        return self.tags.names_for(transaction_ids)

    def assign(self, transaction_id: int, names: list[str]) -> None:
        self.tags.replace_links(transaction_id, [tag.id for tag in self.resolve(names)])

    def require(self, name: str) -> Tag:
        found = self.tags.find_by_keys({tag_key(name)})
        if not found:
            raise NotFoundError()
        return found[0]

    def resolve(self, names: list[str]) -> list[Tag]:
        known = {tag.name_key: tag for tag in self.tags.find_by_keys({tag_key(name) for name in names})}
        missing = [name for name in names if tag_key(name) not in known]
        if self.tags.count() + len(missing) > MAX_TAGS_PER_USER:
            raise UnprocessableError()
        for name in missing:
            known[tag_key(name)] = self.tags.add(Tag(name=name, name_key=tag_key(name)))
        return [known[tag_key(name)] for name in names]

    def rename(self, tag_id: int, payload: TagRename, ip: str | None) -> TagOut:
        tag = self.tags.get(tag_id)
        if any(other.id != tag.id for other in self.tags.find_by_keys({tag_key(payload.name)})):
            raise ConflictError()
        tag.name = payload.name
        tag.name_key = tag_key(payload.name)
        self.audit.record(AuditEvent.TAG_RENAME, ip, self.user_id)
        self.session.commit()
        return self._out(tag.id)

    def delete(self, tag_id: int, ip: str | None) -> None:
        tag = self.tags.get(tag_id)
        self.tags.delete_links(tag.id)
        self.tags.delete(tag)
        self.audit.record(AuditEvent.TAG_DELETE, ip, self.user_id)
        self.session.commit()

    def merge(self, source_id: int, payload: TagMerge, ip: str | None) -> TagOut:
        source, target = self.tags.get(source_id), self.tags.get(payload.target_id)
        if source.id == target.id:
            raise BadRequestError()
        self.tags.move_links(source.id, target.id)
        self.tags.delete_links(source.id)
        self.tags.delete(source)
        self.audit.record(AuditEvent.TAG_MERGE, ip, self.user_id)
        self.session.commit()
        return self._out(target.id)

    def _out(self, tag_id: int) -> TagOut:
        return next(tag for tag in self.list_all() if tag.id == tag_id)

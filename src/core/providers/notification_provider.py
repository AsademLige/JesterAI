from abc import ABC, abstractmethod
from typing import Optional

class INotificationProvider(ABC):
    @abstractmethod
    async def notifivcate(self, receiver_id: int, message:str, delete_delay:int = -1,
                          chat_id: Optional[int] = None) -> bool:
        """
        Абстрактный класс для уведомлений

        receiver_id — telegram id получателя, chat_id — чат, в который уйти сообщение.
        Без chat_id уведомление считается личным и отправляется получателю.
        """
        pass
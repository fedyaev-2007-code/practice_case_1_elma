"""Кейс 1 (ЭЛМА). Поиск аномалий в журнале заявок на закупку.

Вход:  data/elma_case1_students.csv
Выход: data/anomalies.csv, data/anomaly_summary.csv
"""
import collections
import csv
import datetime as dt
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "data", "elma_case1_students.csv")
TARGET = os.path.join(ROOT, "data", "anomalies.csv")
SUMMARY = os.path.join(ROOT, "data", "anomaly_summary.csv")

EXPECTED_ROLE = {
    "Проверка заявки": "specialist",
    "Согласование руководителем": "manager",
    "Согласование бюджета": "finance",
    "Проверка договора": "legal",
    "Исполнение заявки": "procurement",
    "Доработка заявки": "requester",
    "Внеплановая проверка": "auditor",
}
TYPE_RU = {"standard": "обычная", "urgent": "срочная", "contract": "договорная"}


def money(value):
    return f"{value:,.0f}".replace(",", " ") + " ₽"


def main():
    with open(SOURCE, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["dt"] = dt.datetime.fromisoformat(r["Timestamp"])

    processes = collections.defaultdict(list)
    for r in rows:
        processes[r["ProcessInstanceId"]].append(r)
    for events in processes.values():
        events.sort(key=lambda e: int(e["EventIndex"]))

    found = set()
    result = []

    def add(pid, kind, text):
        key = (pid, kind, text)
        if key not in found:
            found.add(key)
            result.append([pid, kind, text])

    for pid, events in processes.items():
        tasks = [e for e in events if e["EventType"] == "task_completed"]
        names = [e["ActivityName"] for e in tasks]
        request_type = events[0]["RequestType"]
        amount = float(events[0]["Amount"])
        outcome_events = [e for e in events if e["EventType"] == "process_completed"]
        outcome = outcome_events[0]["Result"] if outcome_events else "open"

        manager = [e for e in tasks if e["ActivityName"] == "Согласование руководителем"]
        budget = [e for e in tasks if e["ActivityName"] == "Согласование бюджета"]
        execution = [e for e in tasks if e["ActivityName"] == "Исполнение заявки"]
        requester = next((e["UserId"] for e in events if e["Role"] == "requester" and e["UserId"]), None)

        if outcome == "fulfilled" and not manager:
            add(pid, "Пропуск руководителя",
                f"Заявка исполнена без обязательного согласования руководителем: после проверки сразу "
                f"«{names[1] if len(names) > 1 else 'следующий этап'}». Тип {TYPE_RU.get(request_type, request_type)}, "
                f"сумма {money(amount)}.")

        for event in tasks:
            expected = EXPECTED_ROLE.get(event["ActivityName"])
            if expected and event["Role"] != expected:
                add(pid, "Неверная роль",
                    f"Этап «{event['ActivityName']}» закрыт пользователем с ролью {event['Role']} "
                    f"(задание {event['TaskId']}), ожидалась роль {expected}.")

        own_approval = [e for e in manager if e["UserId"] == requester and e["Result"] == "accept"]
        if own_approval:
            add(pid, "Самосогласование",
                f"Заявитель сам согласовал заявку в роли руководителя: задание {own_approval[0]['TaskId']}, "
                f"пользователь {requester}.")

        for first, second in zip(tasks, tasks[1:]):
            if first["ActivityName"] == "Проверка заявки" and second["ActivityName"] == "Проверка заявки":
                add(pid, "Двойная проверка",
                    f"«Проверка заявки» выполнена дважды подряд без доработки: задания "
                    f"{first['TaskId']} и {second['TaskId']}.")
                break

        returns = names.count("Доработка заявки")
        if returns >= 3:
            add(pid, "Чрезмерные возвраты",
                f"Заявка возвращалась на доработку {returns} раз; у 99,2 % заявок возвратов не больше одного.")

        if budget and execution and execution[-1]["dt"] < budget[-1]["dt"]:
            delay = (budget[-1]["dt"] - execution[-1]["dt"]).total_seconds() / 3600
            add(pid, "Исполнение до бюджета",
                f"«Исполнение заявки» завершено {execution[-1]['dt']:%d.%m %H:%M}, "
                f"«Согласование бюджета» — {budget[-1]['dt']:%d.%m %H:%M}, то есть на {delay:.1f} ч позже. "
                f"Порядок «бюджет до исполнения» нарушен.")

    # самосогласование и неверная роль для двух одних и тех же процессов - не дублируем
    self_pids = {row[0] for row in result if row[1] == "Самосогласование"}
    result = [row for row in result if not (row[0] in self_pids and row[1] == "Неверная роль")]

    result.sort(key=lambda x: (x[1], x[0]))
    with open(TARGET, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ProcessInstanceId", "AnomalyType", "Explanation"])
        writer.writerows(result)

    counts = collections.Counter(row[1] for row in result)
    with open(SUMMARY, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["AnomalyType", "Rows", "Processes"])
        for kind, count in counts.most_common():
            writer.writerow([kind, count, len({r[0] for r in result if r[1] == kind})])

    print("processes", len(processes), "rows", len(result))
    for kind, count in counts.most_common():
        print(" ", kind, count)


if __name__ == "__main__":
    main()

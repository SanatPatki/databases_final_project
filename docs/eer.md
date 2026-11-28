# Rested EER diagram

18 tables in three groups. The diagram is drawn from the live foreign keys in `rested`. `Checkin` is a disjoint, total specialization: every check-in is exactly one of `Morning_Checkin` or `Evening_Checkin`, which share its `checkin_id` as their own PK and FK. `kind` is the discriminator.

```mermaid
erDiagram
    %% Profile and schedule
    Student ||--o{ Enrollment : "enrolls (UNIQUE student, section)"
    Section ||--o{ Enrollment : has
    Course  ||--|{ Section : "offered as"
    Section ||--o{ Class_Meeting : "meets (weekday, start, semester bounds)"
    Section ||--o{ Assessment : schedules
    Assessment ||--o{ Assessment_Result : "scored in (UNIQUE assessment, student)"
    Student ||--o{ Assessment_Result : earns

    %% Daily tracking
    Student ||--o{ Checkin : "logs (UNIQUE student, log_date, kind)"
    Checkin ||--o| Morning_Checkin : "kind = morning"
    Checkin ||--o| Evening_Checkin : "kind = evening"
    Evening_Checkin ||--o{ Study_Log : "studied"
    Section ||--o{ Study_Log : "for course"
    Student ||--o{ Caffeine_Log : drinks
    Beverage ||--o{ Caffeine_Log : "served as"

    %% Recommendations and support
    Student ||--o{ Bedtime_Recommendation : "receives"
    Student ||--o{ Alert : receives
    Alert_Rule ||--o{ Alert : "fires (UNIQUE student, rule, wake_date)"
    Campus_Resource ||--o{ Alert_Rule : "linked from"

    Student {
        int student_id PK
        string pseudonym UK
        date dob
        enum chronotype
        int target_min
        enum data_source "pilot | simulated"
    }
    Checkin {
        int checkin_id PK
        int student_id FK
        date log_date "morning = wake date"
        enum kind "morning | evening"
    }
    Morning_Checkin {
        int checkin_id PK, FK
        datetime bed_time
        datetime wake_time
        int latency_min
        int awake_min
        int quality "1-5"
    }
    Evening_Checkin {
        int checkin_id PK, FK
        int stress "1-5"
        int exam_worry "1-5"
    }
    Sleep_Guideline {
        int guideline_id PK
        int min_age
        int max_age
        int min_minutes
        int max_minutes "NULL = minimum only"
    }
```

`Sleep_Guideline` stands alone. The app looks a row up by the student's age on the demo date, and nothing references it by key.

Derived values live in views, not columns: `v_nightly_sleep` (sleep minutes, shortfall, age) and `v_commitment` (dated class meetings unioned with assessments).

Rendered from this diagram: [eer.png](eer.png) (slides) and [eer.svg](eer.svg). All 18 foreign keys in `rested` match the 18 relationships above.

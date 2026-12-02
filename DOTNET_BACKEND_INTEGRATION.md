# دليل التكامل الشامل لمطور الباك إند (.NET Backend Integration Guide)
## منصة مسارك (Masarak) — AI Engine Microservice Integration

> **موجه إلى:** مهندس الباك إند (.NET / ASP.NET Core)  
> **خدمة الذكاء الاصطناعي:** تعمل كـ REST API Microservice على البورت `http://localhost:8000`  
> **التوثيق التفاعلي الحي (Swagger UI):** متاح مباشرة على `http://localhost:8000/docs`  
> **تعاقد الأمان (اختياري):** عند تفعيل `MASARAK_API_KEY` في `.env` يرسل `.NET` الهيدر `X-API-Key`، وعند تفعيل `WEBHOOK_SECRET` يرسل محرك الـ AI الهيدر `X-Webhook-Secret` في كل Callback.

---

## 1. المخطط العام للاتصال (Architecture Flow)

```mermaid
flowchart LR
    Client["📱 Flutter Mobile / 💻 Web"] -->|REST API + JWT| DotNet["⚙️ ASP.NET Core Web API (:5000)"]
    DotNet <--> DB[("🗄️ SQL Server")]
    DotNet -->|"Multipart Upload / JSON + X-API-Key"| AIEngine["🚀 Masarak AI Microservice\n(FastAPI :8000)"]
    AIEngine -.->|"Webhook Callback + X-Webhook-Secret\n(/internal/matching/*/completed)"| DotNet
```

* **تطبيقات الموبايل (Flutter) والويب** تتصل **فقط** بسيرفر الـ `.NET`.
* لرفع السي في من `.NET` إلى AI Engine، استخدم نقاط الرفع المباشر **`/parse-cv/upload`** و **`/evaluate/ats/upload`** (`multipart/form-data`) — **لا ترسل مسارات أقراص محلية تابعة لسيرفر `.NET`** لأن محرك الـ AI يمنع قراءة مسارات خارج مجلداته لأغراض الأمان (`403 Forbidden`) ويعمل غالباً داخل Docker منفصل.

---

## 2. مصفوفة نقاط النهاية المتاحة على سيرفر الـ AI (:8000)

| نقطة النهاية (Endpoint) | الطريقة | الوظيفة | الملاحظات والـ Body |
| :--- | :---: | :--- | :--- |
| `/health` | `GET` | فحص صحة الخدمة وعدد الوظائف النشطة | بدون Body |
| `/parse-cv/upload` | `POST` | **(الموصى به)** رفع ملف السي في (`multipart/form-data`) وتحليله | Form: `file` (PDF/DOCX) + `jobSeekerId` |
| `/parse-cv` | `POST` | تحليل السي في عبر رابط HTTP/HTTPS عام | `{"url": "https://...", "jobSeekerId": "UUID"}` |
| `/evaluate/ats/upload` | `POST` | **(الموصى به)** فحص ATS عبر رفع الملف + JD اختياري | Form: `file` + `targetJobDescription` (اختياري) |
| `/evaluate/ats` | `POST` | فحص ATS عبر رابط HTTP/HTTPS | `{"cvPath": "https://...", "targetJobDescription": "..."}` |
| `/recommend-jobs` | `POST` | ترشيح فوري متزامن لأفضل الوظائف المناسبة بالـ Scores | `{"jobSeekerId": "UUID", "topK": 8, "country": "Egypt"}` |
| `/career-report` | `POST` | التقرير المهني الشامل (عربي/إنجليزي + 12 أسبوع + Google XYZ) | `{"jobSeekerId": "UUID", "topK": 5, "country": "Egypt"}` |
| `/match/job-seeker` | `POST` | بدء مطابقة المرشح في الخلفية (`201 Accepted`) + Webhook | `{"jobSeekerId": "UUID", "scrapedLookbackDays": 30, "topK": 8}` |
| `/match/results/{jobSeekerId}` | `GET` | سحب نتائج المطابقة الخلفية المحفوظة | يرجع `404` قبل الاكتمال |
| `/match/direct-job` | `POST` | بدء مطابقة وظيفة نشرتها شركة في الخلفية (`201 Accepted`) | `{"jobId": "UUID", "jobTitle": "...", "requiredSkills": [...]}` |
| `/match/rank-applicants` | `POST` | **(مسار الشركات)** ترتيب المتقدمين لوظيفة بالذكاء الاصطناعي | `{"jobTitle": "...", "requiredSkills": [...], "topK": 10}` |
| `/verify/github` | `POST` | فحص مستودعات وأكواد حساب GitHub الحي | `{"githubUrl": "https://github.com/...", "claimedSkills": [...]}` |
| `/github/open-source-recommendations` | `POST` | اقتراح مشاريع Open-Source وقضايا `good first issue` | `{"jobSeekerId": "UUID", "skills": [...], "limit": 6}` |
| `/interview/start` | `POST` | بدء محاكاة إنترفيو مخصصة من مشاريع السي في | `{"jobSeekerId": "UUID", "targetRole": "...", "questionCount": 6}` |
| `/interview/evaluate-answer` | `POST` | تقييم إجابة المتقدم بدرجة من 10 + نموذج إجابة | `{"questionText": "...", "candidateAnswer": "...", "targetRole": "..."}` |
| `/cv/build-optimized` | `POST` | توليد وتحميل CV متوافق مع ATS بصيغة `pdf` أو `docx` | `{"jobSeekerId": "UUID", "format": "pdf"}` |
| `/outreach/generate` | `POST` | توليد Cover Letter ورسالة LinkedIn مخصصة | `{"candidateName": "...", "jobTitle": "...", "company": "..."}` |
| `/export/dossier` | `POST` | تصدير التقرير المهني بصيغة `pdf` أو `docx` أو `markdown` | `{"report": {...}, "format": "pdf"}` |
| `/jobs/search` | `GET` | بحث سريع يدعم الرموز التقنية (`.NET`, `C++`, `C#`) والفلاتر | Query: `q`, `country`, `remoteOnly`, `limit` |
| `/jobs/stats` | `GET` | إحصائيات السوق (الوظائف النشطة، الدول، أعلى المهارات) | بدون Body |
| `/jobs/changes` | `GET` | مزامنة الوظائف الجديدة/المغلقة تدريجياً للـ SQL Server | Query: `since=2026-12-01 00:00:00`, `limit` |

---

## 3. كود الـ DTOs المطابق 100% (`DTOs/AiEngineDtos.cs`)

```csharp
using System.Text.Json.Serialization;

namespace Masarak.Api.DTOs.AiEngine;

// --- 1. CV Parsing Response DTOs ---
public class NlpParseCvResponseDto
{
    [JsonPropertyName("jobSeekerId")]
    public string JobSeekerId { get; set; } = string.Empty;

    [JsonPropertyName("parsedAt")]
    public string ParsedAt { get; set; } = string.Empty;

    [JsonPropertyName("data")]
    public ParsedCvDataDto Data { get; set; } = new();
}

public class ParsedCvDataDto
{
    [JsonPropertyName("personalInfo")]
    public PersonalInfoDto PersonalInfo { get; set; } = new();

    [JsonPropertyName("professionalSummary")]
    public string ProfessionalSummary { get; set; } = string.Empty;

    [JsonPropertyName("title")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("primaryDomain")]
    public string PrimaryDomain { get; set; } = string.Empty;

    [JsonPropertyName("seniorityLevel")]
    public string SeniorityLevel { get; set; } = string.Empty;

    [JsonPropertyName("yearsOfExperience")]
    public double YearsOfExperience { get; set; }

    [JsonPropertyName("internshipYears")]
    public double InternshipYears { get; set; }

    [JsonPropertyName("education")]
    public List<EducationItemDto> Education { get; set; } = new();

    [JsonPropertyName("workExperience")]
    public List<WorkExperienceItemDto> WorkExperience { get; set; } = new();

    [JsonPropertyName("projects")]
    public List<ProjectItemDto> Projects { get; set; } = new();

    [JsonPropertyName("certifications")]
    public List<CertificationItemDto> Certifications { get; set; } = new();

    [JsonPropertyName("languages")]
    public List<LanguageItemDto> Languages { get; set; } = new();

    [JsonPropertyName("skills")]
    public List<SkillItemDto> Skills { get; set; } = new();

    [JsonPropertyName("expectedSalary")]
    public decimal? ExpectedSalary { get; set; }

    [JsonPropertyName("workPreference")]
    public string WorkPreference { get; set; } = "HYBRID";

    [JsonPropertyName("availabilityStatus")]
    public string AvailabilityStatus { get; set; } = "OPEN_TO_WORK";
}

public class PersonalInfoDto
{
    [JsonPropertyName("firstName")]
    public string FirstName { get; set; } = string.Empty;

    [JsonPropertyName("lastName")]
    public string LastName { get; set; } = string.Empty;

    [JsonPropertyName("email")]
    public string Email { get; set; } = string.Empty;

    [JsonPropertyName("phone")]
    public string Phone { get; set; } = string.Empty;

    [JsonPropertyName("location")]
    public string? Location { get; set; }

    [JsonPropertyName("linkedinUrl")]
    public string? LinkedinUrl { get; set; }

    [JsonPropertyName("githubUrl")]
    public string? GithubUrl { get; set; }

    [JsonPropertyName("portfolioUrl")]
    public string? PortfolioUrl { get; set; }
}

public class EducationItemDto
{
    [JsonPropertyName("institutionName")]
    public string InstitutionName { get; set; } = string.Empty;

    [JsonPropertyName("degreeType")]
    public string DegreeType { get; set; } = "BACHELOR";

    [JsonPropertyName("fieldOfStudy")]
    public string FieldOfStudy { get; set; } = string.Empty;

    [JsonPropertyName("startDate")]
    public string? StartDate { get; set; }

    [JsonPropertyName("endDate")]
    public string? EndDate { get; set; }

    [JsonPropertyName("isCurrent")]
    public bool IsCurrent { get; set; }

    [JsonPropertyName("gpa")]
    public double? Gpa { get; set; }

    [JsonPropertyName("description")]
    public string? Description { get; set; }
}

public class WorkExperienceItemDto
{
    [JsonPropertyName("companyName")]
    public string CompanyName { get; set; } = string.Empty;

    [JsonPropertyName("jobTitle")]
    public string JobTitle { get; set; } = string.Empty;

    [JsonPropertyName("location")]
    public string? Location { get; set; }

    [JsonPropertyName("startDate")]
    public string? StartDate { get; set; }

    [JsonPropertyName("endDate")]
    public string? EndDate { get; set; }

    [JsonPropertyName("isCurrent")]
    public bool IsCurrent { get; set; }

    [JsonPropertyName("experienceType")]
    public string ExperienceType { get; set; } = "full_time";

    [JsonPropertyName("technologiesUsed")]
    public List<string> TechnologiesUsed { get; set; } = new();

    [JsonPropertyName("description")]
    public string Description { get; set; } = string.Empty;
}

public class ProjectItemDto
{
    [JsonPropertyName("title")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("description")]
    public string Description { get; set; } = string.Empty;

    [JsonPropertyName("technologies")]
    public List<string> Technologies { get; set; } = new();

    [JsonPropertyName("url")]
    public string? Url { get; set; }
}

public class CertificationItemDto
{
    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("issuer")]
    public string? Issuer { get; set; }

    [JsonPropertyName("issueDate")]
    public string? IssueDate { get; set; }

    [JsonPropertyName("credentialUrl")]
    public string? CredentialUrl { get; set; }
}

public class LanguageItemDto
{
    [JsonPropertyName("language")]
    public string Language { get; set; } = string.Empty;

    [JsonPropertyName("proficiency")]
    public string? Proficiency { get; set; }
}

public class SkillItemDto
{
    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("verified")]
    public bool Verified { get; set; }
}

// --- 2. ATS Evaluation DTOs ---
public class AtsScoreResultDto
{
    [JsonPropertyName("overall_score")]
    public double OverallScore { get; set; }

    [JsonPropertyName("grade")]
    public string Grade { get; set; } = "B";

    [JsonPropertyName("verdict")]
    public string Verdict { get; set; } = string.Empty;

    [JsonPropertyName("strengths")]
    public List<string> Strengths { get; set; } = new();

    [JsonPropertyName("improvements")]
    public List<string> Improvements { get; set; } = new();

    [JsonPropertyName("breakdown")]
    public AtsBreakdownDto Breakdown { get; set; } = new();

    [JsonPropertyName("targeted_job_match")]
    public TargetedJobAtsDto? TargetedJobMatch { get; set; }
}

public class AtsBreakdownDto
{
    [JsonPropertyName("section_structure_score")]
    public double SectionStructureScore { get; set; }

    [JsonPropertyName("quantifiable_impact_score")]
    public double QuantifiableImpactScore { get; set; }

    [JsonPropertyName("skill_density_score")]
    public double SkillDensityScore { get; set; }

    [JsonPropertyName("contact_online_presence_score")]
    public double ContactOnlinePresenceScore { get; set; }

    [JsonPropertyName("content_length_score")]
    public double ContentLengthScore { get; set; }
}

public class TargetedJobAtsDto
{
    [JsonPropertyName("keyword_match_score")]
    public double KeywordMatchScore { get; set; }

    [JsonPropertyName("matched_keywords")]
    public List<string> MatchedKeywords { get; set; } = new();

    [JsonPropertyName("missing_keywords")]
    public List<string> MissingKeywords { get; set; } = new();
}

// --- 3. Synchronous Recommendations & Async Matching DTOs ---
public class RecommendJobsResponseDto
{
    [JsonPropertyName("candidateName")]
    public string CandidateName { get; set; } = string.Empty;

    [JsonPropertyName("targetDomain")]
    public string TargetDomain { get; set; } = string.Empty;

    [JsonPropertyName("seniorityAssessment")]
    public string SeniorityAssessment { get; set; } = string.Empty;

    [JsonPropertyName("totalMatched")]
    public int TotalMatched { get; set; }

    [JsonPropertyName("recommendations")]
    public List<MatchedJobEvaluationDto> Recommendations { get; set; } = new();
}

public class MatchedJobEvaluationDto
{
    [JsonPropertyName("job_rank")]
    public int JobRank { get; set; }

    [JsonPropertyName("job_id")]
    public string JobId { get; set; } = string.Empty;

    [JsonPropertyName("job_title")]
    public string JobTitle { get; set; } = string.Empty;

    [JsonPropertyName("company")]
    public string Company { get; set; } = string.Empty;

    [JsonPropertyName("location")]
    public string Location { get; set; } = string.Empty;

    [JsonPropertyName("source_url")]
    public string SourceUrl { get; set; } = string.Empty;

    [JsonPropertyName("agent_match_score")]
    public double AgentMatchScore { get; set; }

    [JsonPropertyName("agent_skills_score")]
    public double AgentSkillsScore { get; set; }

    [JsonPropertyName("agent_seniority_score")]
    public double AgentSeniorityScore { get; set; }

    [JsonPropertyName("agent_gap_points_to_100")]
    public double AgentGapPointsTo100 { get; set; }

    [JsonPropertyName("matched_skills")]
    public List<string> MatchedSkills { get; set; } = new();

    [JsonPropertyName("missing_skills")]
    public List<string> MissingSkills { get; set; } = new();

    [JsonPropertyName("scoring_rationale")]
    public string ScoringRationale { get; set; } = string.Empty;

    [JsonPropertyName("exact_action_to_100")]
    public string ExactActionTo100 { get; set; } = string.Empty;
}

public class DirectJobAcceptedResponseDto
{
    [JsonPropertyName("type")]
    public string Type { get; set; } = "direct";

    [JsonPropertyName("status")]
    public string Status { get; set; } = "accepted";

    [JsonPropertyName("requestId")]
    public string? RequestId { get; set; }

    [JsonPropertyName("jobId")]
    public string JobId { get; set; } = string.Empty;

    [JsonPropertyName("acceptedAt")]
    public string AcceptedAt { get; set; } = string.Empty;
}

public class JobSeekerAcceptedResponseDto
{
    [JsonPropertyName("type")]
    public string Type { get; set; } = "job-seeker";

    [JsonPropertyName("status")]
    public string Status { get; set; } = "accepted";

    [JsonPropertyName("requestId")]
    public string RequestId { get; set; } = string.Empty;

    [JsonPropertyName("jobSeekerId")]
    public string JobSeekerId { get; set; } = string.Empty;

    [JsonPropertyName("scrapedLookbackDays")]
    public int ScrapedLookbackDays { get; set; }

    [JsonPropertyName("acceptedAt")]
    public string AcceptedAt { get; set; } = string.Empty;
}

// --- 4. GitHub Verification DTOs ---
public class GitHubVerifyRequestDto
{
    [JsonPropertyName("githubUrl")]
    public string GithubUrl { get; set; } = string.Empty;

    [JsonPropertyName("claimedSkills")]
    public List<string> ClaimedSkills { get; set; } = new();
}

public class GitHubVerificationReportDto
{
    [JsonPropertyName("username")]
    public string Username { get; set; } = string.Empty;

    [JsonPropertyName("is_valid_user")]
    public bool IsValidUser { get; set; }

    [JsonPropertyName("public_repos_count")]
    public int PublicReposCount { get; set; }

    [JsonPropertyName("verified_languages")]
    public List<string> VerifiedLanguages { get; set; } = new();

    [JsonPropertyName("proof_of_work_summary")]
    public string ProofOfWorkSummary { get; set; } = string.Empty;
}
```

---

## 4. خدمة الاتصال الآمنة في C# (`Services/MasarakAiService.cs`)

> يعتمد هذا التنفيذ على `MultipartFormDataContent` لنقاط `/parse-cv/upload` و `/evaluate/ats/upload` بدلاً من تمرير مسارات أقراص محلية.

```csharp
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Masarak.Api.DTOs.AiEngine;

namespace Masarak.Api.Services;

public interface IMasarakAiService
{
    Task<NlpParseCvResponseDto?> ParseCvUploadAsync(Stream fileStream, string fileName, string jobSeekerId, CancellationToken ct = default);
    Task<AtsScoreResultDto?> EvaluateAtsUploadAsync(Stream fileStream, string fileName, string? targetJobDescription = null, CancellationToken ct = default);
    Task<RecommendJobsResponseDto?> RecommendJobsAsync(string jobSeekerId, int topK = 8, string? country = null, bool remoteOnly = false, CancellationToken ct = default);
    Task<JobSeekerAcceptedResponseDto?> TriggerJobSeekerMatchingAsync(string jobSeekerId, int lookbackDays = 30, int topK = 8, string? country = null, bool remoteOnly = false, CancellationToken ct = default);
    Task<DirectJobAcceptedResponseDto?> TriggerDirectJobMatchingAsync(string jobId, string jobTitle, string jobDescription, List<string> requiredSkills, string experienceLevel = "Junior", CancellationToken ct = default);
    Task<GitHubVerificationReportDto?> VerifyGitHubAsync(string githubUrl, List<string> claimedSkills, CancellationToken ct = default);
}

public class MasarakAiService : IMasarakAiService
{
    private readonly HttpClient _httpClient;
    private readonly ILogger<MasarakAiService> _logger;

    public MasarakAiService(HttpClient httpClient, ILogger<MasarakAiService> logger)
    {
        _httpClient = httpClient;
        _logger = logger;
    }

    public async Task<NlpParseCvResponseDto?> ParseCvUploadAsync(Stream fileStream, string fileName, string jobSeekerId, CancellationToken ct = default)
    {
        try
        {
            using var form = new MultipartFormDataContent();
            using var streamContent = new StreamContent(fileStream);
            streamContent.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            form.Add(streamContent, "file", fileName);
            form.Add(new StringContent(jobSeekerId), "jobSeekerId");

            var response = await _httpClient.PostAsync("/parse-cv/upload", form, ct);
            response.EnsureSuccessStatusCode();
            return await response.Content.ReadFromJsonAsync<NlpParseCvResponseDto>(cancellationToken: ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to parse uploaded CV for JobSeeker {Id}", jobSeekerId);
            return null;
        }
    }

    public async Task<AtsScoreResultDto?> EvaluateAtsUploadAsync(Stream fileStream, string fileName, string? targetJobDescription = null, CancellationToken ct = default)
    {
        try
        {
            using var form = new MultipartFormDataContent();
            using var streamContent = new StreamContent(fileStream);
            streamContent.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            form.Add(streamContent, "file", fileName);
            if (!string.IsNullOrWhiteSpace(targetJobDescription))
                form.Add(new StringContent(targetJobDescription), "targetJobDescription");

            var response = await _httpClient.PostAsync("/evaluate/ats/upload", form, ct);
            response.EnsureSuccessStatusCode();
            return await response.Content.ReadFromJsonAsync<AtsScoreResultDto>(cancellationToken: ct);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to evaluate ATS for {FileName}", fileName);
            return null;
        }
    }

    public async Task<RecommendJobsResponseDto?> RecommendJobsAsync(string jobSeekerId, int topK = 8, string? country = null, bool remoteOnly = false, CancellationToken ct = default)
    {
        var payload = new { jobSeekerId, topK, country, remoteOnly };
        var response = await _httpClient.PostAsJsonAsync("/recommend-jobs", payload, ct);
        if (!response.IsSuccessStatusCode) return null;
        return await response.Content.ReadFromJsonAsync<RecommendJobsResponseDto>(cancellationToken: ct);
    }

    public async Task<JobSeekerAcceptedResponseDto?> TriggerJobSeekerMatchingAsync(string jobSeekerId, int lookbackDays = 30, int topK = 8, string? country = null, bool remoteOnly = false, CancellationToken ct = default)
    {
        var payload = new { jobSeekerId, scrapedLookbackDays = lookbackDays, topK, country, remoteOnly };
        var response = await _httpClient.PostAsJsonAsync("/match/job-seeker", payload, ct);
        if (!response.IsSuccessStatusCode) return null;
        return await response.Content.ReadFromJsonAsync<JobSeekerAcceptedResponseDto>(cancellationToken: ct);
    }

    public async Task<DirectJobAcceptedResponseDto?> TriggerDirectJobMatchingAsync(string jobId, string jobTitle, string jobDescription, List<string> requiredSkills, string experienceLevel = "Junior", CancellationToken ct = default)
    {
        var payload = new { jobId, jobTitle, jobDescription, requiredSkills, experienceLevel, topK = 10 };
        var response = await _httpClient.PostAsJsonAsync("/match/direct-job", payload, ct);
        if (!response.IsSuccessStatusCode) return null;
        return await response.Content.ReadFromJsonAsync<DirectJobAcceptedResponseDto>(cancellationToken: ct);
    }

    public async Task<GitHubVerificationReportDto?> VerifyGitHubAsync(string githubUrl, List<string> claimedSkills, CancellationToken ct = default)
    {
        var payload = new GitHubVerifyRequestDto { GithubUrl = githubUrl, ClaimedSkills = claimedSkills };
        var response = await _httpClient.PostAsJsonAsync("/verify/github", payload, ct);
        if (!response.IsSuccessStatusCode) return null;
        return await response.Content.ReadFromJsonAsync<GitHubVerificationReportDto>(cancellationToken: ct);
    }
}
```

---

## 5. التسجيل في `Program.cs` وإعدادات `appsettings.json`

### في `appsettings.json`:
```json
{
  "AiEngine": {
    "BaseUrl": "http://localhost:8000",
    "ApiKey": "",
    "WebhookSecret": ""
  }
}
```

### في `Program.cs`:
```csharp
builder.Services.AddHttpClient<IMasarakAiService, MasarakAiService>((sp, client) =>
{
    var config = sp.GetRequiredService<IConfiguration>();
    var baseUrl = config["AiEngine:BaseUrl"] ?? "http://localhost:8000";
    client.BaseAddress = new Uri(baseUrl);
    client.Timeout = TimeSpan.FromSeconds(60);

    var apiKey = config["AiEngine:ApiKey"];
    if (!string.IsNullOrWhiteSpace(apiKey))
    {
        client.DefaultRequestHeaders.Add("X-API-Key", apiKey);
    }
});
```

---

## 6. الكنترولرز (CV Upload + Webhook Receiver)

### 1. كنترولر رفع وفحص السي في (`Controllers/CvController.cs`):
```csharp
using Microsoft.AspNetCore.Mvc;
using Masarak.Api.Services;

namespace Masarak.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
public class CvController : ControllerBase
{
    private readonly IMasarakAiService _aiService;

    public CvController(IMasarakAiService aiService)
    {
        _aiService = aiService;
    }

    [HttpPost("upload")]
    public async Task<IActionResult> UploadAndParseCv([FromForm] IFormFile file, [FromForm] string jobSeekerId, CancellationToken ct)
    {
        if (file == null || file.Length == 0)
            return BadRequest(new { message = "No file uploaded" });

        await using var parseStream = file.OpenReadStream();
        var parseResult = await _aiService.ParseCvUploadAsync(parseStream, file.FileName, jobSeekerId, ct);
        if (parseResult == null)
            return StatusCode(502, new { message = "AI extraction failed" });

        await using var atsStream = file.OpenReadStream();
        var atsResult = await _aiService.EvaluateAtsUploadAsync(atsStream, file.FileName, ct: ct);

        // يرد سريعاً بـ 201 Accepted ويبدأ الحساب في الخلفية
        var matchingJob = await _aiService.TriggerJobSeekerMatchingAsync(jobSeekerId, ct: ct);

        return Ok(new
        {
            message = "CV parsed and profile extracted successfully",
            profile = parseResult.Data,
            ats = atsResult,
            matchingTask = matchingJob
        });
    }
}
```

### 2. استقبال إشعارات الـ Webhook في .NET (`Controllers/InternalMatchingController.cs`):
```csharp
using System.Text.Json;
using Microsoft.AspNetCore.Mvc;

namespace Masarak.Api.Controllers;

[ApiController]
[Route("internal/matching")]
public class InternalMatchingController : ControllerBase
{
    private readonly IConfiguration _config;

    public InternalMatchingController(IConfiguration config) => _config = config;

    private bool IsAuthorizedWebhook()
    {
        var expected = _config["AiEngine:WebhookSecret"];
        if (string.IsNullOrWhiteSpace(expected)) return true;
        return Request.Headers.TryGetValue("X-Webhook-Secret", out var provided) && provided == expected;
    }

    [HttpPost("scraped/completed")]
    public IActionResult OnScrapedMatchingCompleted([FromBody] JsonElement payload)
    {
        if (!IsAuthorizedWebhook()) return Unauthorized();
        // payload يحوي: requestId, jobSeekerId, status, upsertedMatches, matches[...]
        return Ok(new { received = true });
    }

    [HttpPost("direct/completed")]
    public IActionResult OnDirectJobMatchingCompleted([FromBody] JsonElement payload)
    {
        if (!IsAuthorizedWebhook()) return Unauthorized();
        // payload يحوي: requestId, jobId, status, upsertedMatches, matches[...]
        return Ok(new { received = true });
    }
}
```

---

## 7. كيفية تشغيل واختبار المنظومة

1. **تشغيل سيرفر الـ AI (`FastAPI :8000`):**
   - عبر اللانشر الموحد `RUN_MASARAK.bat` (الاختيار `2`)، أو مباشرة:
     ```cmd
     python run_api.py
     ```
2. **فحص الـ Swagger UI:**
   - افتح **`http://localhost:8000/docs`** وتأكد من استجابة **`GET /health` -> `200 OK`**.
3. **تشغيل Docker معاً:**
   - `docker compose up --build` (يُشغّل `masarak_ai_api` على `:8000` و `masarak_ai_dashboard` على `:8501`).

import Foundation

/// Broader, more naturally-phrased questions (no explicit user ID / exact date) -
/// a second, harder eval set meant to stress-test NL understanding rather than
/// tool-call plumbing (which the first 100-question templated set already covers).
enum SampleQuestions {
    static let general: [String] = [
        "Did anyone log in at unusually off-hours times?",
        "Which user uses USB devices the most across the whole dataset?",
        "Is any employee sending a lot of email outside the company?",
        "Who currently poses the highest insider threat risk?",
        "Which employee shows signs of preparing to resign and steal data?",
        "Was there any unusual activity last night?",
        "Has the server seen any recent password-guessing attacks?",
        "What department does user CEL0561 work in?",
        "Compare the risk level between users AAM0658 and NWT0098",
        "Did anyone visit job-hunting websites?",
        "What's the weather like in Hanoi today?",
        "Who is AAM0658's direct manager?",
        "Is there any sign of an administrator abusing system privileges?",
        "Did anyone copy an unusually large number of files to USB last week?",
        "Is there a user who both used USB and sent external email around the same time?",
        "Give me an overview of the internal security situation",
        "Which user has a notable personality score?",
        "List a few recent logon events in the system",
        "What's the authentic recipe for beef pho?",
        "Has any server crashed?",
    ]
}

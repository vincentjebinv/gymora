/* ============================================================
   GYMORA Landing Page JavaScript
   Vanilla JS — isolated from existing dashboard scripts.
   ============================================================ */

(function () {
  "use strict";

  // ---------- Mobile Navigation Toggle ----------
  var navToggle = document.getElementById("landing-nav-toggle");
  var navMenu = document.getElementById("landing-nav-menu");

  if (navToggle && navMenu) {
    navToggle.addEventListener("click", function () {
      var isOpen = navMenu.classList.contains("open");
      navMenu.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", !isOpen);
    });

    // Close menu when clicking a nav link
    var navLinks = navMenu.querySelectorAll(".landing-nav-link");
    navLinks.forEach(function (link) {
      link.addEventListener("click", function () {
        navMenu.classList.remove("open");
        navToggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  // ---------- Smooth Scroll for Anchor Links ----------
  document.querySelectorAll('a[href^="#"]').forEach(function (anchor) {
    anchor.addEventListener("click", function (e) {
      var targetId = this.getAttribute("href");
      if (targetId === "#") return;
      var target = document.querySelector(targetId);
      if (target) {
        e.preventDefault();
        var navHeight = document.getElementById("landing-nav")?.offsetHeight || 80;
        var targetPosition = target.getBoundingClientRect().top + window.pageYOffset - navHeight - 16;
        window.scrollTo({ top: targetPosition, behavior: "smooth" });
      }
    });
  });

  // ---------- Navbar Scroll Effect ----------
  var navbar = document.getElementById("landing-nav");
  if (navbar) {
    window.addEventListener("scroll", function () {
      if (window.scrollY > 50) {
        navbar.style.borderBottom = "1px solid var(--landing-border)";
        navbar.style.background = "rgba(10, 10, 11, 0.95)";
      } else {
        navbar.style.background = "rgba(10, 10, 11, 0.8)";
      }
    });
  }

  // ---------- Contact Form Submission ----------
  var contactForm = document.getElementById("landing-contact-form");
  if (contactForm) {
    contactForm.addEventListener("submit", async function (e) {
      e.preventDefault();
      var btn = contactForm.querySelector('button[type="submit"]');
      var statusEl = document.getElementById("landing-contact-status");
      var nameInput = document.getElementById("contact-name");
      var emailInput = document.getElementById("contact-email");
      var messageInput = document.getElementById("contact-message");
      var csrfInput = contactForm.querySelector('input[name="csrf_token"]');

      var name = (nameInput?.value || "").trim();
      var email = (emailInput?.value || "").trim();
      var message = (messageInput?.value || "").trim();

      function showStatus(text, isError) {
        if (!statusEl) return;
        statusEl.textContent = text;
        statusEl.className = "landing-form-note " + (isError ? "landing-form-status--error" : "landing-form-status--success");
      }

      if (!name || !email || !message) {
        showStatus("Please fill in your name, email, and message.", true);
        return;
      }

      var originalText = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Sending...";
      showStatus("", false);

      try {
        var headers = { "Content-Type": "application/json" };
        if (csrfInput && csrfInput.value) {
          headers["X-CSRFToken"] = csrfInput.value;
        }
        var resp = await fetch(contactForm.getAttribute("action") || "/landing/contact", {
          method: "POST",
          headers: headers,
          body: JSON.stringify({ name: name, email: email, message: message })
        });
        var result = await resp.json().catch(function () { return {}; });
        if (resp.ok && result.ok) {
          showStatus(result.message || "Thank you! Your message has been sent.", false);
          contactForm.reset();
        } else {
          showStatus(result.error || "Could not send your message. Please try again.", true);
        }
      } catch (err) {
        showStatus("Network error while sending your message. Please try again.", true);
      } finally {
        btn.disabled = false;
        btn.textContent = originalText;
      }
    });
  }

  // ---------- Intersection Observer for Fade-in Animations ----------
  if ("IntersectionObserver" in window) {
    var observerOptions = { threshold: 0.1, rootMargin: "0px 0px -50px 0px" };
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.style.opacity = "1";
          entry.target.style.transform = "translateY(0)";
          observer.unobserve(entry.target);
        }
      });
    }, observerOptions);

    var animateElements = document.querySelectorAll(
      ".landing-feature-card, .landing-plan-card, .landing-trainer-card, .landing-experience-card"
    );
    animateElements.forEach(function (el) {
      el.style.opacity = "0";
      el.style.transform = "translateY(30px)";
      el.style.transition = "opacity 0.6s ease, transform 0.6s ease";
      observer.observe(el);
    });
  }

  // ---------- Set active nav link on scroll ----------
  var sections = document.querySelectorAll("section[id]");
  var navLinks = document.querySelectorAll(".landing-nav-link");

  function setActiveNav() {
    var scrollPos = window.scrollY + 120;
    sections.forEach(function (section) {
      var top = section.offsetTop;
      var bottom = top + section.offsetHeight;
      var id = section.getAttribute("id");
      if (scrollPos >= top && scrollPos < bottom) {
        navLinks.forEach(function (link) {
          link.classList.remove("landing-nav-link--active");
          if (link.getAttribute("href") === "#" + id) {
            link.classList.add("landing-nav-link--active");
          }
        });
      }
    });
  }

  window.addEventListener("scroll", setActiveNav);
  setActiveNav();

})();
